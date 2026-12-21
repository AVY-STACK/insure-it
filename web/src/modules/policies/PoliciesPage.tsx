import { Link } from 'react-router-dom';
import { DataTable } from '@/components/DataTable';
import { PageHeader } from '@/components/PageHeader';
import type { Column, TableFilter } from '@/components/table-state';
import { apiRequest } from '@/lib/api/client';
import { formatDate, formatInr } from '@/lib/format';
import { useAllPages, useServerList } from '@/lib/api/lists';
import type { Page } from '@/lib/api/lists';
import type { InsurerOut, PolicySummary, PolicyTypeOut, PlantOut } from '@/lib/api/models';
import { useCan } from './can';
import { POLICY_STATUS_OPTIONS, PolicyStatusChip } from './status';

const nonEmpty = (v: string | undefined) => (v === '' ? undefined : v);
const linkClass =
  'inline-flex min-h-touch items-center rounded-control bg-brand px-4 font-medium text-on-brand hover:bg-brand-hover';

/** C2: every policy of the company, filtered and searched on the server. */
export function PoliciesPage() {
  const canEdit = useCan('policies.edit');
  const types = useAllPages<PolicyTypeOut>(['policy-types'], '/policy-types');
  const insurers = useAllPages<InsurerOut>(['insurers'], '/insurers');
  const plants = useAllPages<PlantOut>(['plants'], '/plants');

  const list = useServerList<PolicySummary>({
    key: ['policies'],
    fetchPage: (cursor, state) =>
      apiRequest<Page<PolicySummary>>('/policies', {
        query: {
          limit: 25,
          cursor: cursor ?? undefined,
          policy_type_id: nonEmpty(state.filters.type),
          insurer_id: nonEmpty(state.filters.insurer),
          plant_id: nonEmpty(state.filters.plant),
          status: nonEmpty(state.filters.status),
          q: nonEmpty(state.search.trim()),
        },
      }),
  });

  const columns: Column<PolicySummary>[] = [
    {
      id: 'policy_no',
      header: 'Policy no.',
      cell: (p) => (
        <Link
          to={`/policies/${p.id}`}
          className="text-brand underline hover:text-brand-hover"
          data-testid={`policy-link-${p.id}`}
        >
          {p.policy_no}
        </Link>
      ),
    },
    { id: 'type', header: 'Type', cell: (p) => p.type_name },
    { id: 'insurer', header: 'Insurer', cell: (p) => p.insurer_name },
    {
      id: 'period',
      header: 'Period',
      cell: (p) => `${formatDate(p.period_from)} to ${formatDate(p.period_to)}`,
    },
    { id: 'sum', header: 'Sum insured', cell: (p) => formatInr(p.sum_insured) },
    { id: 'status', header: 'Status', cell: (p) => <PolicyStatusChip status={p.status} /> },
  ];

  const opt = <T,>(rows: T[] | undefined, v: (r: T) => string, l: (r: T) => string) =>
    (rows ?? []).map((r) => ({ value: v(r), label: l(r) }));
  const filters: TableFilter<PolicySummary>[] = [
    {
      id: 'type',
      label: 'Type',
      options: opt(
        types.data,
        (t) => t.id,
        (t) => t.name,
      ),
      match: () => true,
    },
    {
      id: 'insurer',
      label: 'Insurer',
      options: opt(
        insurers.data,
        (i) => i.id,
        (i) => i.name,
      ),
      match: () => true,
    },
    {
      id: 'plant',
      label: 'Plant',
      options: opt(
        plants.data,
        (p) => p.id,
        (p) => p.name,
      ),
      match: () => true,
    },
    { id: 'status', label: 'Status', options: POLICY_STATUS_OPTIONS, match: () => true },
  ];
  const add = canEdit ? (
    <Link to="/policies/new" className={linkClass} data-testid="add-policy">
      Add policy
    </Link>
  ) : undefined;

  return (
    <>
      <PageHeader title="Policies" />
      <DataTable
        noun="policies"
        nounSingular="policy"
        testId="policies-table"
        columns={columns}
        rows={list.rows}
        rowKey={(p) => p.id}
        state={list.state}
        onStateChange={list.setState}
        filters={filters}
        hasPrev={list.hasPrev}
        hasNext={list.hasNext}
        loading={list.loading}
        error={list.error}
        onRetry={list.refetch}
        searchPlaceholder="Search by policy number"
        empty={{
          title: 'No policies yet',
          description: 'Add a policy to track its cover, premiums and renewal.',
          action: add,
        }}
        actions={add}
      />
    </>
  );
}
