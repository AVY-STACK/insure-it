import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { Card } from '@/components/Card';
import { PageHeader } from '@/components/PageHeader';
import { SegmentedTabs } from '@/components/SegmentedTabs';
import { ErrorState, LoadingState } from '@/components/states';
import { apiRequest } from '@/lib/api/client';
import { formatDate, formatInr } from '@/lib/format';
import type { PolicyOut } from '@/lib/api/models';
import { useCan } from './can';
import { PolicyStatusChip } from './status';

const TABS = [
  { id: 'coverage', label: 'Coverage' },
  { id: 'premiums', label: 'Premiums' },
  { id: 'reminders', label: 'Reminders' },
  { id: 'documents', label: 'Documents' },
  { id: 'claims', label: 'Claims' },
  { id: 'details', label: 'Details' },
];

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <p className="text-small text-text-muted">{label}</p>
      <p className="mt-1 text-heading font-semibold">{value}</p>
    </Card>
  );
}

const Empty = ({ children }: { children: string }) => (
  <p className="py-6 text-center text-body text-text-muted">{children}</p>
);

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-body">
        <thead>
          <tr className="text-small text-text-muted">
            {head.map((h) => (
              <th key={h} scope="col" className="px-3 py-2 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-border">
              {r.map((c, j) => (
                <td key={j} className="px-3 py-2">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Panel({ policy, tab }: { policy: PolicyOut; tab: string }) {
  if (tab === 'coverage') {
    if (policy.register_only) return <Empty>This type of policy is kept as a register only.</Empty>;
    if (policy.coverage.length === 0) {
      return <Empty>No cover lines yet. Add what this policy covers, plant by plant.</Empty>;
    }
    return (
      <Table
        head={['Plant', 'Basis', 'Covers', 'Sum insured', 'Current value']}
        rows={policy.coverage.map((c) => [
          c.plant_code,
          c.basis === 'asset' ? 'Assets' : 'Stock',
          c.asset_class ?? c.stock_category ?? 'All',
          formatInr(c.sum_insured),
          c.result?.value ? formatInr(c.result.value) : 'Not available',
        ])}
      />
    );
  }
  if (tab === 'premiums') {
    if (policy.instalments.length === 0) return <Empty>No premium schedule has been added.</Empty>;
    return (
      <Table
        head={['No.', 'Due', 'Amount', 'Paid on', 'Reference']}
        rows={policy.instalments.map((i) => [
          String(i.instalment_no),
          formatDate(i.due_date),
          formatInr(i.amount),
          i.paid_on ? formatDate(i.paid_on) : 'Not paid',
          i.payment_ref ?? '',
        ])}
      />
    );
  }
  if (tab === 'details') {
    const rows: [string, string][] = [
      ['Policy no.', policy.policy_no],
      ['Insurer', policy.insurer_name],
      ['Broker', policy.broker ?? 'Not set'],
      ['Period', `${formatDate(policy.period_from)} to ${formatDate(policy.period_to)}`],
      ['Premium', formatInr(policy.premium_total)],
      ['Premium frequency', policy.premium_frequency],
      ['Insurer claims email', policy.insurer_claims_email ?? 'Not set'],
      [
        'Tell insurer within',
        policy.intimation_days ? `${String(policy.intimation_days)} days` : 'Not set',
      ],
    ];
    return (
      <dl className="grid gap-3 sm:grid-cols-2">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt className="text-small text-text-muted">{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
    );
  }
  const later: Record<string, string> = {
    reminders: 'No reminders yet.',
    documents: 'No documents yet.',
    claims: 'No claims on this policy.',
  };
  return <Empty>{later[tab] ?? ''}</Empty>;
}

/** C3: one policy, its cover, premiums and details. */
export function PolicyDetailPage() {
  const { policyId = '' } = useParams();
  const canEdit = useCan('policies.edit');
  const [tab, setTab] = useState('coverage');
  const q = useQuery({
    queryKey: ['policy', policyId],
    queryFn: () => apiRequest<PolicyOut>(`/policies/${policyId}`),
  });
  if (q.isPending) return <LoadingState label="Loading this policy" />;
  if (q.isError) {
    return (
      <ErrorState
        message="We could not find this page. It may have been removed, or you may not have access."
        error={q.error}
      />
    );
  }
  const p = q.data;
  return (
    <>
      <PageHeader
        title={`${p.type_name} · ${p.policy_no}`}
        intro={
          <span className="inline-flex flex-wrap items-center gap-2">
            {p.insurer_name} <PolicyStatusChip status={p.status} />
          </span>
        }
        actions={
          canEdit && (
            <Link
              to={`/policies/${p.id}/edit`}
              className="inline-flex min-h-touch items-center rounded-control border border-control-border bg-surface px-4 font-medium text-brand shadow-soft-sm hover:bg-brand-subtle"
            >
              Edit policy
            </Link>
          )
        }
      />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Sum insured" value={formatInr(p.sum_insured)} />
        <Stat label="Premium" value={formatInr(p.premium_total)} />
        <Stat label="Deductible" value={formatInr(p.deductible)} />
        <Stat
          label="Renewal"
          value={p.renewal_date ? formatDate(p.renewal_date) : formatDate(p.period_to)}
        />
      </div>
      <div className="mb-4 overflow-x-auto">
        <SegmentedTabs label="Policy sections" items={TABS} value={tab} onChange={setTab} />
      </div>
      <Card>
        <Panel policy={p} tab={tab} />
      </Card>
    </>
  );
}
