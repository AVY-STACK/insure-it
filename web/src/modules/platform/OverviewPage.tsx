import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Banner } from '@/components/Banner';
import { Card } from '@/components/Card';
import { PageHeader } from '@/components/PageHeader';
import { ErrorState, LoadingState } from '@/components/states';
import { apiRequest } from '@/lib/api/client';
import type { PlatformOverview } from '@/lib/api/models';
import { formatDate } from '@/lib/format';

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-card border border-border bg-surface p-4">
      <p className="text-small text-text-muted">{label}</p>
      <p className="text-figure font-semibold tabular-nums">{value}</p>
    </div>
  );
}

/** Warnings first, then counts. Platform sees no company business data here (spec 8.8). */
export function OverviewPage() {
  const overview = useQuery({
    queryKey: ['platform-overview'],
    queryFn: () => apiRequest<PlatformOverview>('/platform/overview'),
  });
  if (overview.isPending) return <LoadingState label="Loading the overview" />;
  if (overview.isError) {
    return (
      <ErrorState
        message="Could not load the overview. Check your connection and try again."
        error={overview.error}
        onRetry={() => void overview.refetch()}
      />
    );
  }
  const o = overview.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Platform overview" />
      <div className="flex flex-col gap-3" data-testid="platform-warnings">
        {o.retention_rules_unset > 0 && (
          <Banner
            tone="warning"
            action={
              <Link to="/platform/retention-rules" className="font-medium underline">
                Set retention rules
              </Link>
            }
          >
            Retention periods are not set for {o.retention_rules_unset} record types.
          </Banner>
        )}
        {!o.notice_published && (
          <Banner
            tone="warning"
            action={
              <Link to="/platform/consent-notices" className="font-medium underline">
                Publish a notice
              </Link>
            }
          >
            No consent notice is published. Companies cannot save personal details.
          </Banner>
        )}
      </div>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Active groups" value={o.groups_active} />
        <Stat label="Companies" value={o.companies} />
        <Stat label="Subscriptions requested" value={o.subscriptions_requested} />
        <Stat label="Active support grants" value={o.active_support_grants} />
      </div>
      <Card title="Subscriptions ending in 30 days">
        {o.subscriptions_ending_30_days.length === 0 ? (
          <p className="text-body text-text-muted">No subscriptions ending in the next 30 days.</p>
        ) : (
          <ul className="divide-y divide-border">
            {o.subscriptions_ending_30_days.map((s) => (
              <li key={s.id} className="flex justify-between gap-3 py-2 text-body">
                <span>{s.company_name}</span>
                <span className="text-text-muted">Ends {formatDate(s.ends_on)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
