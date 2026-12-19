import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '@/components/Button';
import { DataTable } from '@/components/DataTable';
import { Dialog } from '@/components/Dialog';
import { StatusChip } from '@/components/StatusChip';
import { useClientTable } from '@/components/table-state';
import type { Column } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { useAllPages } from '@/lib/api/lists';
import type { ConsentOut, UserOut } from '@/lib/api/models';
import { formatDate } from '@/lib/format';
import { WithdrawDialog } from '@/modules/privacy/WithdrawDialog';
import { UserStatusChip } from './status';

function ConsentsDialog({ user, onClose }: { user: UserOut; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [withdrawing, setWithdrawing] = useState<ConsentOut | null>(null);
  const consents = useQuery({
    queryKey: ['user-consent', user.id],
    queryFn: () => apiRequest<{ items: ConsentOut[] }>(`/users/${user.id}/consent`),
  });
  return (
    <>
      <Dialog
        open={withdrawing === null}
        size="form"
        title={`Consents of ${user.name}`}
        // Hiding this dialog behind the withdraw dialog fires its close event; that must not unmount both.
        onClose={() => {
          if (withdrawing === null) onClose();
        }}
        actions={<Button onClick={onClose}>Close</Button>}
        data-testid="consents-dialog"
      >
        {consents.isPending ? (
          <p role="status">Loading</p>
        ) : consents.isError ? (
          <p role="alert">Could not load the consents. Try again.</p>
        ) : consents.data.items.length === 0 ? (
          <p>No consents recorded.</p>
        ) : (
          <ul className="divide-y divide-border">
            {consents.data.items.map((c) => (
              <li
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2 text-small"
              >
                <span>
                  <span className="font-medium">{c.purpose}</span> · notice version{' '}
                  {c.notice_version} · given {formatDate(c.given_at)}
                </span>
                {c.withdrawn_at ? (
                  <StatusChip tone="neutral">{`Withdrawn ${formatDate(c.withdrawn_at)}`}</StatusChip>
                ) : (
                  <Button
                    variant="quiet"
                    onClick={() => {
                      setWithdrawing(c);
                    }}
                    data-testid={`withdraw-consent-${c.id}`}
                  >
                    Withdraw consent
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Dialog>
      {withdrawing && (
        <WithdrawDialog
          open
          path={`/users/${user.id}/withdraw-consent`}
          purpose={withdrawing.purpose}
          onBehalfOf={user.name}
          onCancel={() => {
            setWithdrawing(null);
          }}
          onDone={() => {
            setWithdrawing(null);
            toast.success('Consent withdrawn');
            void queryClient.invalidateQueries({ queryKey: ['user-consent', user.id] });
            void queryClient.invalidateQueries({ queryKey: ['users'] });
          }}
        />
      )}
    </>
  );
}

/** Company Admin view: whose consent is on record, with withdrawal on a person's behalf. */
export function PrivacyAdminPanel() {
  const users = useAllPages<UserOut>(['users', 'all'], '/users');
  const [selected, setSelected] = useState<UserOut | null>(null);
  const columns: Column<UserOut>[] = [
    {
      id: 'name',
      header: 'Person',
      cell: (u) => u.name,
      sortValue: (u) => u.name,
      searchText: (u) => u.name,
    },
    { id: 'status', header: 'Status', cell: (u) => <UserStatusChip status={u.status} /> },
    {
      id: 'consents',
      header: 'Consents',
      cell: (u) =>
        u.status === 'anonymised' ? null : (
          <Button
            variant="quiet"
            onClick={() => {
              setSelected(u);
            }}
            aria-label={`View consents of ${u.name}`}
            data-testid={`consents-${u.id}`}
          >
            View consents
          </Button>
        ),
    },
  ];
  const table = useClientTable({
    rows: users.data ?? [],
    columns,
    initialSort: { id: 'name', dir: 'asc' },
  });
  return (
    <>
      <DataTable
        noun="people"
        nounSingular="person"
        testId="privacy-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(u) => u.id}
        state={table.state}
        onStateChange={table.setState}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={users.isFetching}
        error={users.error}
        onRetry={() => void users.refetch()}
        searchPlaceholder="Search by name"
        empty={{ title: 'No people yet', description: 'Consents show here once people are added.' }}
      />
      {selected && (
        <ConsentsDialog
          user={selected}
          onClose={() => {
            setSelected(null);
          }}
        />
      )}
    </>
  );
}
