import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { Popover } from '@/components/Popover';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import type { UserOut } from '@/lib/api/models';
import { useAllPages, useServerList } from '@/lib/api/lists';
import type { Page } from '@/lib/api/lists';
import { CLAIMS_PURPOSE } from '@/lib/useConsent';
import { WithdrawDialog } from '@/modules/privacy/WithdrawDialog';
import { UserStatusChip } from './status';
import type { UsersBase } from './usersBases';
import type { Column, TableFilter } from '@/components/table-state';
import type { PlantOut } from '@/lib/api/models';

const STATUS_OPTIONS = [
  { value: 'invited', label: 'Invited' },
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
  { value: 'anonymised', label: 'Former user' },
];

const nonEmpty = (v: string | undefined) => (v === '' ? undefined : v);

type Action = { kind: 'deactivate' | 'reactivate' | 'withdraw'; user: UserOut } | null;

export function UsersTable({ base }: { base: UsersBase }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [action, setAction] = useState<Action>(null);
  const [error, setError] = useState<string | null>(null);

  const list = useServerList<UserOut>({
    key: ['users', base.api],
    fetchPage: (cursor, state) =>
      apiRequest<Page<UserOut>>(base.api, {
        query: {
          limit: 25,
          cursor: cursor ?? undefined,
          status: nonEmpty(state.filters.status),
          email: nonEmpty(state.search.trim()),
        },
      }),
  });
  const plants = useAllPages<PlantOut>(['plants'], '/plants', {}, base.company);
  const plantNames = new Map((base.company ? (plants.data ?? []) : []).map((p) => [p.id, p.name]));

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['users', base.api] });
  const change = useMutation({
    mutationFn: ({ kind, user }: { kind: 'deactivate' | 'reactivate' | 'resend'; user: UserOut }) =>
      apiRequest(`${base.api}/${user.id}/${kind === 'resend' ? 'resend-invite' : kind}`, {
        method: 'POST',
        body: {},
      }),
    onSuccess: async (_d, { kind }) => {
      setAction(null);
      toast.success(
        kind === 'resend'
          ? 'Invite sent'
          : kind === 'deactivate'
            ? 'Person deactivated'
            : 'Person reactivated',
      );
      await refresh();
    },
    onError: (e) => {
      setError(describeError(e, 'Could not make that change. Try again.'));
    },
  });

  const columns: Column<UserOut>[] = [
    {
      id: 'name',
      header: 'Name',
      cell: (u) =>
        u.status === 'anonymised' ? (
          u.name
        ) : (
          <Link
            to={`${base.app}/${u.id}/edit`}
            className="text-brand underline hover:text-brand-hover"
            data-testid={`user-link-${u.id}`}
          >
            {u.name}
          </Link>
        ),
    },
    { id: 'email', header: 'Email', cell: (u) => u.email ?? 'Not set' },
    ...(base.company
      ? [
          {
            id: 'roles',
            header: 'Roles',
            cell: (u: UserOut) =>
              u.is_admin && u.roles.length === 0
                ? 'Admin'
                : u.roles.map((r) => r.name).join(', ') || 'Not set',
          },
          {
            id: 'plants',
            header: 'Plants',
            cell: (u: UserOut) =>
              u.plant_ids.length === 0
                ? 'All plants'
                : u.plant_ids.map((id) => plantNames.get(id) ?? '…').join(', '),
          },
        ]
      : []),
    { id: 'status', header: 'Status', cell: (u) => <UserStatusChip status={u.status} /> },
    {
      id: 'actions',
      header: 'Actions',
      cell: (u) =>
        u.status === 'anonymised' ? null : (
          <Popover
            label={`Actions for ${u.name}`}
            data-testid={`user-actions-${u.id}`}
            panelClassName="w-52"
            trigger={<span className="px-2 text-small font-medium text-brand">Actions</span>}
          >
            {(close) => (
              <div className="flex flex-col">
                {u.status === 'invited' && (
                  <MenuItem
                    testId={`resend-${u.id}`}
                    onClick={() => {
                      close();
                      change.mutate({ kind: 'resend', user: u });
                    }}
                  >
                    Send invite again
                  </MenuItem>
                )}
                {u.status === 'inactive' ? (
                  <MenuItem
                    testId={`reactivate-${u.id}`}
                    onClick={() => {
                      close();
                      setError(null);
                      setAction({ kind: 'reactivate', user: u });
                    }}
                  >
                    Reactivate
                  </MenuItem>
                ) : (
                  <MenuItem
                    testId={`deactivate-${u.id}`}
                    onClick={() => {
                      close();
                      setError(null);
                      setAction({ kind: 'deactivate', user: u });
                    }}
                  >
                    Deactivate
                  </MenuItem>
                )}
                {base.company && (
                  <MenuItem
                    testId={`withdraw-${u.id}`}
                    onClick={() => {
                      close();
                      setAction({ kind: 'withdraw', user: u });
                    }}
                  >
                    Withdraw consent
                  </MenuItem>
                )}
              </div>
            )}
          </Popover>
        ),
    },
  ];
  const filters: TableFilter<UserOut>[] = [
    { id: 'status', label: 'Status', options: STATUS_OPTIONS, match: () => true },
  ];

  return (
    <>
      <DataTable
        noun={base.noun}
        nounSingular={base.nounSingular}
        testId="users-table"
        columns={columns}
        rows={list.rows}
        rowKey={(u) => u.id}
        state={list.state}
        onStateChange={list.setState}
        filters={filters}
        hasPrev={list.hasPrev}
        hasNext={list.hasNext}
        loading={list.loading}
        error={list.error}
        onRetry={list.refetch}
        searchPlaceholder="Search by exact email"
        empty={{
          title: `No ${base.noun} yet`,
          description: 'Add the first person to get started.',
          action: (
            <Link
              to={`${base.app}/new`}
              className="inline-flex min-h-touch items-center rounded-control bg-brand px-4 font-medium text-on-brand hover:bg-brand-hover"
            >
              Add {base.nounSingular}
            </Link>
          ),
        }}
        actions={
          <Link
            to={`${base.app}/new`}
            data-testid="add-user"
            className="inline-flex min-h-touch items-center rounded-control bg-brand px-4 font-medium text-on-brand hover:bg-brand-hover"
          >
            Add {base.nounSingular}
          </Link>
        }
      />

      <ConfirmDialog
        open={action?.kind === 'deactivate' || action?.kind === 'reactivate'}
        title={`${action?.kind === 'reactivate' ? 'Reactivate' : 'Deactivate'} ${action?.user.name ?? ''}?`}
        confirmLabel={action?.kind === 'reactivate' ? 'Reactivate' : 'Deactivate'}
        busyLabel="Saving"
        busy={change.isPending}
        error={error}
        onCancel={() => {
          setAction(null);
        }}
        onConfirm={() => {
          if (action && action.kind !== 'withdraw')
            change.mutate({ kind: action.kind, user: action.user });
        }}
      >
        {action?.kind === 'reactivate'
          ? 'They will be able to sign in again.'
          : 'They will not be able to sign in. Nothing is deleted.'}
      </ConfirmDialog>

      {action?.kind === 'withdraw' && (
        <WithdrawDialog
          open
          path={`${base.api}/${action.user.id}/withdraw-consent`}
          purpose={CLAIMS_PURPOSE}
          onBehalfOf={action.user.name}
          onCancel={() => {
            setAction(null);
          }}
          onDone={() => {
            setAction(null);
            toast.success('Consent withdrawn');
            void refresh();
          }}
        />
      )}
    </>
  );
}

function MenuItem({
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
