import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { TextAreaField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { Popover } from '@/components/Popover';
import { StatusChip } from '@/components/StatusChip';
import { useClientTable } from '@/components/table-state';
import type { Column, TableFilter } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { useAllPages } from '@/lib/api/lists';
import type { CompanyOut, SubscriptionOut } from '@/lib/api/models';
import { formatDate } from '@/lib/format';

export function subscriptionLabel(s: SubscriptionOut | undefined): {
  tone: 'info' | 'success' | 'neutral';
  label: string;
} {
  if (!s) return { tone: 'neutral', label: 'None' };
  if (s.status === 'requested') return { tone: 'info', label: 'Requested' };
  if (s.status === 'active')
    return { tone: 'success', label: `Active until ${formatDate(s.ends_on)}` };
  return { tone: 'neutral', label: 'Ended' };
}

type Dialog = { kind: 'pause' | 'unpause' | 'request'; company: CompanyOut } | null;

export function CompaniesPage() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const companies = useAllPages<CompanyOut>(['companies'], '/companies');
  const subs = useAllPages<SubscriptionOut>(['subscriptions'], '/subscriptions');
  const [dialog, setDialog] = useState<Dialog>(null);
  const [reason, setReason] = useState('');
  const [reasonError, setReasonError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);

  // The newest subscription per company decides what is shown.
  const latest = new Map<string, SubscriptionOut>();
  for (const s of [...(subs.data ?? [])].sort((a, b) => a.created_at.localeCompare(b.created_at))) {
    latest.set(s.company_id, s);
  }

  const close = () => {
    setDialog(null);
    setReason('');
    setReasonError(undefined);
    setError(null);
  };
  const run = useMutation({
    mutationFn: ({ kind, company }: NonNullable<Dialog> & { reason?: string }) =>
      kind === 'pause'
        ? apiRequest(`/companies/${company.id}/pause`, {
            method: 'POST',
            body: { reason: reason.trim() },
          })
        : kind === 'unpause'
          ? apiRequest(`/companies/${company.id}/unpause`, { method: 'POST', body: {} })
          : apiRequest(`/companies/${company.id}/subscription-requests`, {
              method: 'POST',
              body: {},
            }),
    onSuccess: async (_d, { kind }) => {
      toast.success(
        kind === 'pause'
          ? 'Company paused'
          : kind === 'unpause'
            ? 'Company unpaused'
            : 'Subscription requested',
      );
      close();
      await queryClient.invalidateQueries({ queryKey: ['companies'] });
      await queryClient.invalidateQueries({ queryKey: ['subscriptions'] });
    },
    onError: (e) => {
      setError(describeError(e, 'Could not make that change. Try again.'));
    },
  });

  const columns: Column<CompanyOut>[] = [
    {
      id: 'name',
      header: 'Company',
      cell: (c) => c.name,
      sortValue: (c) => c.name,
      searchText: (c) => c.name,
    },
    {
      id: 'alias',
      header: 'Alias',
      cell: (c) => c.alias,
      sortValue: (c) => c.alias,
      searchText: (c) => c.alias,
    },
    { id: 'erp', header: 'ERP type', cell: (c) => c.erp_type ?? 'Not set' },
    {
      id: 'sub',
      header: 'Subscription',
      cell: (c) => {
        const s = subscriptionLabel(latest.get(c.id));
        return <StatusChip tone={s.tone}>{s.label}</StatusChip>;
      },
    },
    {
      id: 'access',
      header: 'Access',
      cell: (c) => (
        <StatusChip tone={c.paused ? 'warning' : 'success'}>
          {c.paused ? 'Paused' : 'On'}
        </StatusChip>
      ),
    },
    {
      id: 'actions',
      header: 'Actions',
      cell: (c) => {
        const sub = latest.get(c.id);
        const canRequest = !sub || sub.status === 'ended';
        return (
          <Popover
            label={`Actions for ${c.name}`}
            data-testid={`company-actions-${c.alias}`}
            panelClassName="w-56"
            trigger={<span className="px-2 text-small font-medium text-brand">Actions</span>}
          >
            {(closeMenu) => (
              <div className="flex flex-col">
                {canRequest && (
                  <MenuButton
                    testId={`request-${c.alias}`}
                    onClick={() => {
                      closeMenu();
                      setDialog({ kind: 'request', company: c });
                    }}
                  >
                    Request subscription
                  </MenuButton>
                )}
                {c.paused ? (
                  <MenuButton
                    testId={`unpause-${c.alias}`}
                    onClick={() => {
                      closeMenu();
                      setDialog({ kind: 'unpause', company: c });
                    }}
                  >
                    Unpause company
                  </MenuButton>
                ) : (
                  <MenuButton
                    testId={`pause-${c.alias}`}
                    onClick={() => {
                      closeMenu();
                      setDialog({ kind: 'pause', company: c });
                    }}
                  >
                    Pause company
                  </MenuButton>
                )}
              </div>
            )}
          </Popover>
        );
      },
    },
  ];
  const filters: TableFilter<CompanyOut>[] = [
    {
      id: 'access',
      label: 'Access',
      options: [
        { value: 'on', label: 'On' },
        { value: 'paused', label: 'Paused' },
      ],
      match: (c, v) => (v === 'paused') === c.paused,
    },
    {
      id: 'sub',
      label: 'Subscription',
      options: [
        { value: 'requested', label: 'Requested' },
        { value: 'active', label: 'Active' },
        { value: 'ended', label: 'Ended' },
        { value: 'none', label: 'None' },
      ],
      match: (c, v) => (latest.get(c.id)?.status ?? 'none') === v,
    },
  ];
  const table = useClientTable({
    rows: companies.data ?? [],
    columns,
    filters,
    initialSort: { id: 'name', dir: 'asc' },
  });

  const add = (
    <Link
      to="/group/companies/new"
      data-testid="add-company"
      className="inline-flex min-h-touch items-center rounded-control bg-brand px-4 font-medium text-on-brand hover:bg-brand-hover"
    >
      Add company
    </Link>
  );

  return (
    <>
      <PageHeader title="Companies" />
      <DataTable
        noun="companies"
        nounSingular="company"
        testId="companies-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(c) => c.id}
        state={table.state}
        onStateChange={table.setState}
        filters={filters}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={companies.isFetching}
        error={companies.error}
        onRetry={() => void companies.refetch()}
        searchPlaceholder="Search by name or alias"
        empty={{
          title: 'No companies yet',
          description: 'Add your first company to get started.',
          action: add,
        }}
        actions={add}
      />
      <ConfirmDialog
        open={dialog?.kind === 'pause'}
        title={`Pause ${dialog?.company.name ?? ''}?`}
        confirmLabel="Pause company"
        busyLabel="Pausing"
        destructive
        busy={run.isPending}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (!reason.trim()) {
            setReasonError('Say why the company is being paused.');
            return;
          }
          if (dialog) run.mutate(dialog);
        }}
        data-testid="pause-dialog"
      >
        <p>
          People in {dialog?.company.name} will lose access at their next sign-in or within 15
          minutes. Nothing is deleted.
        </p>
        <TextAreaField
          label="Reason"
          value={reason}
          maxLength={500}
          onChange={(e) => {
            setReason(e.target.value);
          }}
          error={reasonError}
          data-testid="pause-reason"
        />
      </ConfirmDialog>
      <ConfirmDialog
        open={dialog?.kind === 'unpause'}
        title={`Give ${dialog?.company.name ?? ''} access again?`}
        confirmLabel="Unpause company"
        busyLabel="Unpausing"
        busy={run.isPending}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (dialog) run.mutate(dialog);
        }}
      >
        People will be able to sign in again.
      </ConfirmDialog>
      <ConfirmDialog
        open={dialog?.kind === 'request'}
        title={`Ask AVY to activate ${dialog?.company.name ?? ''}?`}
        confirmLabel="Send request"
        busyLabel="Sending"
        busy={run.isPending}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (dialog) run.mutate(dialog);
        }}
        data-testid="request-dialog"
      >
        People can sign in once AVY activates the subscription.
      </ConfirmDialog>
    </>
  );
}

function MenuButton({
  children,
  onClick,
  testId,
}: {
  children: string;
  onClick: () => void;
  testId: string;
}) {
  return (
    <button
      type="button"
      data-testid={testId}
      onClick={onClick}
      className="flex min-h-touch w-full items-center rounded-control px-3 text-left text-small hover:bg-brand-subtle"
    >
      {children}
    </button>
  );
}
