import { PageHeader } from '@/components/PageHeader';
import { DataTable } from '@/components/DataTable';
import { useClientTable } from '@/components/table-state';
import type { Column } from '@/components/table-state';
import { useAllPages } from '@/lib/api/lists';
import type { GrantOut, GroupOut } from '@/lib/api/models';
import { formatDateTime } from '@/lib/format';
import { GrantStatusChip } from '@/modules/access/SupportAccessPanel';

/** Active support grants across all groups. Platform sees who gave access and until when, nothing of the data. */
export function GrantsPage() {
  const grants = useAllPages<GrantOut>(['platform-grants'], '/platform/support-grants');
  const groups = useAllPages<GroupOut>(['groups'], '/groups');
  const groupName = new Map((groups.data ?? []).map((g) => [g.id, g.name]));
  const columns: Column<GrantOut>[] = [
    {
      id: 'group',
      header: 'Group',
      cell: (g) => groupName.get(g.group_id) ?? 'Unknown',
      sortValue: (g) => groupName.get(g.group_id) ?? '',
    },
    {
      id: 'scope',
      header: 'Scope',
      cell: (g) => (g.scope === 'group' ? 'Whole group' : 'One company'),
    },
    {
      id: 'mode',
      header: 'Mode',
      cell: (g) => (g.mode === 'read_only' ? 'Read only' : 'Read and edit'),
    },
    {
      id: 'ends',
      header: 'Ends',
      cell: (g) => formatDateTime(g.ends_at),
      sortValue: (g) => g.ends_at,
    },
    { id: 'reason', header: 'Reason', cell: (g) => g.reason },
    { id: 'status', header: 'Status', cell: (g) => <GrantStatusChip grant={g} /> },
  ];
  const table = useClientTable({
    rows: grants.data ?? [],
    columns,
    initialSort: { id: 'ends', dir: 'asc' },
  });
  return (
    <>
      <PageHeader title="Support grants" />
      <DataTable
        noun="grants"
        nounSingular="grant"
        testId="platform-grants-table"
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
          title: 'No active support grants',
          description: 'Companies and groups give access when they need help.',
        }}
      />
    </>
  );
}
