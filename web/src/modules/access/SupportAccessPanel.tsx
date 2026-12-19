import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { TextAreaField, TextField, SelectField } from '@/components/Field';
import { StatusChip } from '@/components/StatusChip';
import { useClientTable } from '@/components/table-state';
import type { Column } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { useAllPages } from '@/lib/api/lists';
import type { CompanyOption, GrantOut } from '@/lib/api/models';
import { formatDateTime, istLocalToIso } from '@/lib/format';
import { useAuth } from '@/modules/auth/AuthProvider';

const MAX_DAYS = 30;

export function GrantStatusChip({ grant }: { grant: Pick<GrantOut, 'active' | 'revoked_at'> }) {
  if (grant.active) return <StatusChip tone="success">Active</StatusChip>;
  return <StatusChip tone="neutral">{grant.revoked_at ? 'Revoked' : 'Expired'}</StatusChip>;
}

function GiveAccessDialog({ onClose }: { onClose: () => void }) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();
  const isGroup = user?.tier === 'group';
  const companies = useAllPages<CompanyOption>(
    ['group-companies'],
    '/group/companies',
    {},
    isGroup,
  );
  const [scope, setScope] = useState('group');
  const [mode, setMode] = useState<'read_only' | 'read_write'>('read_only');
  const [ends, setEnds] = useState('');
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<{ ends?: string; reason?: string }>({});
  const [error, setError] = useState<string | null>(null);

  const give = useMutation({
    mutationFn: (endsAt: string) =>
      apiRequest('/support-grants', {
        method: 'POST',
        body: {
          scope: isGroup && scope === 'group' ? 'group' : 'company',
          company_id: isGroup ? (scope === 'group' ? undefined : scope) : user?.company?.id,
          mode,
          ends_at: endsAt,
          reason: reason.trim(),
        },
      }),
    onSuccess: async () => {
      toast.success('Support access given');
      await queryClient.invalidateQueries({ queryKey: ['support-grants'] });
      onClose();
    },
    onError: (e) => {
      setError(describeError(e, 'Could not give access. Try again.'));
    },
  });

  const submit = () => {
    const next: typeof errors = {};
    let endsAt = '';
    if (!ends) next.ends = 'Choose when access ends.';
    else {
      endsAt = istLocalToIso(ends);
      const at = new Date(endsAt).getTime();
      if (at <= Date.now()) next.ends = 'Choose a time in the future.';
      else if (at > Date.now() + MAX_DAYS * 86_400_000)
        next.ends = `Access can last at most ${String(MAX_DAYS)} days.`;
    }
    if (!reason.trim()) next.reason = 'Say why access is needed.';
    setErrors(next);
    setError(null);
    if (Object.keys(next).length === 0) give.mutate(endsAt);
  };

  return (
    <ConfirmDialog
      open
      title="Give support access"
      confirmLabel="Give access"
      busyLabel="Giving access"
      busy={give.isPending}
      error={error}
      onCancel={onClose}
      onConfirm={submit}
      data-testid="grant-dialog"
    >
      <div className="flex flex-col gap-4">
        {isGroup && (
          <SelectField
            label="Scope"
            value={scope}
            onChange={(e) => {
              setScope(e.target.value);
            }}
            options={[
              { value: 'group', label: 'Whole group' },
              ...(companies.data ?? []).map((c) => ({ value: c.id, label: c.name })),
            ]}
            data-testid="grant-scope"
          />
        )}
        <SelectField
          label="Mode"
          value={mode}
          onChange={(e) => {
            setMode(e.target.value as 'read_only' | 'read_write');
          }}
          options={[
            { value: 'read_only', label: 'Read only' },
            { value: 'read_write', label: 'Read and edit' },
          ]}
          data-testid="grant-mode"
        />
        {mode === 'read_write' && (
          <Banner tone="warning" data-testid="grant-write-warning">
            AVY support will be able to change your data until this ends.
          </Banner>
        )}
        <TextField
          label="Ends"
          type="datetime-local"
          hint={`India time (IST). At most ${String(MAX_DAYS)} days ahead.`}
          value={ends}
          onChange={(e) => {
            setEnds(e.target.value);
          }}
          error={errors.ends}
          data-testid="grant-ends"
        />
        <TextAreaField
          label="Reason"
          value={reason}
          maxLength={500}
          onChange={(e) => {
            setReason(e.target.value);
          }}
          error={errors.reason}
          data-testid="grant-reason"
        />
      </div>
    </ConfirmDialog>
  );
}

/** Company and Group Admins: who from AVY can see this data, until when, and a way to end it now. */
export function SupportAccessPanel() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();
  const grants = useAllPages<GrantOut>(['support-grants'], '/support-grants');
  const [giving, setGiving] = useState(false);
  const [ending, setEnding] = useState<GrantOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const revoke = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/support-grants/${id}/revoke`, { method: 'POST', body: {} }),
    onSuccess: async () => {
      setEnding(null);
      toast.success('Access ended');
      await queryClient.invalidateQueries({ queryKey: ['support-grants'] });
    },
    onError: (e) => {
      setError(describeError(e, 'Could not end the access. Try again.'));
    },
  });

  const columns: Column<GrantOut>[] = [
    {
      id: 'mode',
      header: 'Mode',
      cell: (g) => (g.mode === 'read_only' ? 'Read only' : 'Read and edit'),
    },
    ...(user?.tier === 'group'
      ? [
          {
            id: 'scope',
            header: 'Scope',
            cell: (g: GrantOut) => (g.scope === 'group' ? 'Whole group' : 'One company'),
          },
        ]
      : []),
    {
      id: 'from',
      header: 'From',
      cell: (g) => formatDateTime(g.starts_at),
      sortValue: (g) => g.starts_at,
    },
    {
      id: 'ends',
      header: 'Ends',
      cell: (g) => formatDateTime(g.ends_at),
      sortValue: (g) => g.ends_at,
    },
    { id: 'reason', header: 'Reason', cell: (g) => g.reason },
    { id: 'status', header: 'Status', cell: (g) => <GrantStatusChip grant={g} /> },
    {
      id: 'actions',
      header: 'Actions',
      cell: (g) =>
        g.active ? (
          <Button
            variant="quiet"
            onClick={() => {
              setError(null);
              setEnding(g);
            }}
            data-testid={`end-grant-${g.id}`}
          >
            End access now
          </Button>
        ) : null,
    },
  ];
  const table = useClientTable({
    rows: grants.data ?? [],
    columns,
    initialSort: { id: 'ends', dir: 'desc' },
  });

  return (
    <>
      <DataTable
        noun="grants"
        nounSingular="grant"
        testId="grants-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(g) => g.id}
        state={table.state}
        onStateChange={table.setState}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={grants.isFetching}
        error={grants.error}
        onRetry={() => void grants.refetch()}
        empty={{
          title: 'No support access given',
          description:
            user?.tier === 'group'
              ? "AVY cannot see your companies' data."
              : 'AVY cannot see your data.',
        }}
        actions={
          <Button
            onClick={() => {
              setGiving(true);
            }}
            data-testid="give-access"
          >
            Give access
          </Button>
        }
      />
      {giving && (
        <GiveAccessDialog
          onClose={() => {
            setGiving(false);
          }}
        />
      )}
      <ConfirmDialog
        open={ending !== null}
        title="End support access now?"
        confirmLabel="End access"
        busyLabel="Ending"
        destructive
        busy={revoke.isPending}
        error={error}
        onCancel={() => {
          setEnding(null);
        }}
        onConfirm={() => {
          if (ending) revoke.mutate(ending.id);
        }}
      >
        AVY support will lose access straight away.
      </ConfirmDialog>
    </>
  );
}
