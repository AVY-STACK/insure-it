import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { TextField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { StatusChip } from '@/components/StatusChip';
import { useClientTable } from '@/components/table-state';
import type { Column, TableFilter } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { useAllPages } from '@/lib/api/lists';
import type { GroupOut, SubscriptionOut } from '@/lib/api/models';
import { formatDate, todayIst } from '@/lib/format';

const DAY_MS = 86_400_000;

/** Ending within 30 days is highlighted (spec 8.8). Dates are IST calendar days. */
export function endsSoon(
  s: Pick<SubscriptionOut, 'status' | 'ends_on'>,
  today: string = todayIst(),
): boolean {
  if (s.status !== 'active' || !s.ends_on) return false;
  const days = (Date.parse(`${s.ends_on}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / DAY_MS;
  return days >= 0 && days <= 30;
}

function SubscriptionChip({ s }: { s: SubscriptionOut }) {
  if (s.status === 'requested') return <StatusChip tone="info">Requested</StatusChip>;
  if (s.status === 'ended') return <StatusChip tone="neutral">Ended</StatusChip>;
  return endsSoon(s) ? (
    <StatusChip tone="warning">{`Ends ${formatDate(s.ends_on)}`}</StatusChip>
  ) : (
    <StatusChip tone="success">{`Active until ${formatDate(s.ends_on)}`}</StatusChip>
  );
}

function GroupsCard() {
  const groups = useAllPages<GroupOut>(['groups'], '/groups');
  const columns: Column<GroupOut>[] = [
    {
      id: 'name',
      header: 'Name',
      cell: (g) => g.name,
      sortValue: (g) => g.name,
      searchText: (g) => g.name,
    },
    {
      id: 'alias',
      header: 'Alias',
      cell: (g) => g.alias,
      sortValue: (g) => g.alias,
      searchText: (g) => g.alias,
    },
    {
      id: 'status',
      header: 'Status',
      cell: (g) => (
        <StatusChip tone={g.status === 'active' ? 'success' : 'neutral'}>
          {g.status === 'active' ? 'Active' : 'Inactive'}
        </StatusChip>
      ),
    },
  ];
  const table = useClientTable({
    rows: groups.data ?? [],
    columns,
    initialSort: { id: 'name', dir: 'asc' },
  });
  const add = (
    <Link
      to="/platform/groups/new"
      data-testid="add-group"
      className="inline-flex min-h-touch items-center rounded-control bg-brand px-4 font-medium text-on-brand hover:bg-brand-hover"
    >
      Add group
    </Link>
  );
  return (
    <Card title="Groups">
      <DataTable
        noun="groups"
        nounSingular="group"
        testId="groups-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(g) => g.id}
        state={table.state}
        onStateChange={table.setState}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={groups.isFetching}
        error={groups.error}
        onRetry={() => void groups.refetch()}
        searchPlaceholder="Search by name or alias"
        empty={{
          title: 'No groups yet',
          description: 'Add the first group to get started.',
          action: add,
        }}
        actions={add}
      />
    </Card>
  );
}

type Act = { kind: 'activate' | 'end'; sub: SubscriptionOut } | null;

function SubscriptionsCard() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const subs = useAllPages<SubscriptionOut>(['subscriptions', 'platform'], '/subscriptions');
  const [act, setAct] = useState<Act>(null);
  const [starts, setStarts] = useState(todayIst());
  const [ends, setEnds] = useState('');
  const [startsError, setStartsError] = useState<string | undefined>();
  const [endsError, setEndsError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);

  const close = () => {
    setAct(null);
    setError(null);
    setStartsError(undefined);
    setEndsError(undefined);
  };
  const run = useMutation({
    mutationFn: ({ kind, sub }: NonNullable<Act>) =>
      kind === 'activate'
        ? apiRequest(`/subscriptions/${sub.id}/activate`, {
            method: 'POST',
            body: { starts_on: starts, ends_on: ends || undefined },
          })
        : apiRequest(`/subscriptions/${sub.id}/end`, { method: 'POST', body: {} }),
    onSuccess: async (_d, { kind }) => {
      toast.success(kind === 'activate' ? 'Subscription activated' : 'Subscription ended');
      close();
      await queryClient.invalidateQueries({ queryKey: ['subscriptions'] });
      await queryClient.invalidateQueries({ queryKey: ['platform-overview'] });
    },
    onError: (e) => {
      setError(describeError(e, 'Could not make that change. Try again.'));
    },
  });

  const columns: Column<SubscriptionOut>[] = [
    {
      id: 'company',
      header: 'Company',
      cell: (s) => s.company_name,
      sortValue: (s) => s.company_name,
      searchText: (s) => s.company_name,
    },
    { id: 'status', header: 'Subscription', cell: (s) => <SubscriptionChip s={s} /> },
    {
      id: 'from',
      header: 'Starts',
      cell: (s) => formatDate(s.starts_on),
      sortValue: (s) => s.starts_on,
    },
    { id: 'to', header: 'Ends', cell: (s) => formatDate(s.ends_on), sortValue: (s) => s.ends_on },
    {
      id: 'actions',
      header: 'Actions',
      cell: (s) =>
        s.status === 'requested' ? (
          <Button
            variant="quiet"
            onClick={() => {
              setStarts(todayIst());
              setEnds('');
              setAct({ kind: 'activate', sub: s });
            }}
            data-testid={`activate-${s.company_name}`}
            aria-label={`Activate ${s.company_name}`}
          >
            Activate
          </Button>
        ) : s.status === 'active' ? (
          <Button
            variant="quiet"
            onClick={() => {
              setAct({ kind: 'end', sub: s });
            }}
            aria-label={`End subscription of ${s.company_name}`}
          >
            End subscription
          </Button>
        ) : null,
    },
  ];
  const filters: TableFilter<SubscriptionOut>[] = [
    {
      id: 'status',
      label: 'Status',
      options: [
        { value: 'requested', label: 'Requested' },
        { value: 'active', label: 'Active' },
        { value: 'ended', label: 'Ended' },
      ],
      match: (s, v) => s.status === v,
    },
    {
      id: 'soon',
      label: 'Ending',
      options: [{ value: 'soon', label: 'In 30 days' }],
      match: (s) => endsSoon(s),
    },
  ];
  const table = useClientTable({
    rows: subs.data ?? [],
    columns,
    filters,
    initialSort: { id: 'to', dir: 'asc' },
  });

  return (
    <Card title="Subscriptions">
      <DataTable
        noun="subscriptions"
        nounSingular="subscription"
        testId="subs-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(s) => s.id}
        state={table.state}
        onStateChange={table.setState}
        filters={filters}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={subs.isFetching}
        error={subs.error}
        onRetry={() => void subs.refetch()}
        searchPlaceholder="Search by company"
        empty={{
          title: 'No subscriptions yet',
          description: 'A Group Admin requests one for each company.',
        }}
      />
      <ConfirmDialog
        open={act?.kind === 'activate'}
        title={`Activate ${act?.sub.company_name ?? ''}?`}
        confirmLabel="Activate subscription"
        busyLabel="Activating"
        busy={run.isPending}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (!act) return;
          if (!starts) {
            setStartsError('Choose the start date.');
            return;
          }
          if (ends && ends < starts) {
            setStartsError(undefined);
            setEndsError('The end date must be after the start date.');
            return;
          }
          setStartsError(undefined);
          setEndsError(undefined);
          run.mutate(act);
        }}
        data-testid="activate-dialog"
      >
        <div className="flex flex-col gap-4">
          <TextField
            label="Starts on"
            type="date"
            value={starts}
            error={startsError}
            onChange={(e) => {
              setStarts(e.target.value);
            }}
            data-testid="sub-starts"
          />
          <TextField
            label="Ends on"
            type="date"
            optional
            hint="Leave empty for one year from the start."
            value={ends}
            error={endsError}
            onChange={(e) => {
              setEnds(e.target.value);
            }}
            data-testid="sub-ends"
          />
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={act?.kind === 'end'}
        title={`End the subscription of ${act?.sub.company_name ?? ''}?`}
        confirmLabel="End subscription"
        busyLabel="Ending"
        destructive
        busy={run.isPending}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (act) run.mutate(act);
        }}
      >
        People in the company will not be able to sign in. Nothing is deleted.
      </ConfirmDialog>
    </Card>
  );
}

export function GroupsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Groups and subscriptions" />
      <GroupsCard />
      <SubscriptionsCard />
    </div>
  );
}
