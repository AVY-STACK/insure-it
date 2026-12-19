import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { PageHeader } from '@/components/PageHeader';
import { StatusChip } from '@/components/StatusChip';
import { ErrorState, LoadingState } from '@/components/states';
import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { ConsentOut } from '@/lib/api/models';
import { formatDate } from '@/lib/format';
import { useAuth } from '@/modules/auth/AuthProvider';
import { WithdrawDialog } from '@/modules/privacy/WithdrawDialog';

/** My privacy: what I have consented to, withdrawing it, and the history. */
export function PrivacyPage() {
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const [withdrawing, setWithdrawing] = useState<ConsentOut | null>(null);
  const consents = useQuery({
    queryKey: ['my-privacy'],
    queryFn: () => apiRequest<{ items: ConsentOut[] }>(endpoints.privacy),
  });

  if (consents.isPending) return <LoadingState label="Loading your consents" />;
  if (consents.isError) {
    return (
      <ErrorState
        message="Could not load your consents. Check your connection and try again."
        error={consents.error}
        onRetry={() => void consents.refetch()}
      />
    );
  }
  const items = consents.data.items;
  const active = items.filter((c) => !c.withdrawn_at);
  const history = items.filter((c) => c.withdrawn_at);

  return (
    <div className="flex max-w-180 flex-col gap-6">
      <PageHeader title="My privacy" />
      <Card title="Your consents">
        {active.length === 0 ? (
          <p className="text-body text-text-muted" data-testid="no-consents">
            You have no active consents.
          </p>
        ) : (
          <ul className="divide-y divide-border">
            {active.map((c) => (
              <li
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
                data-testid="consent-row"
              >
                <div>
                  <p className="font-medium">{c.purpose}</p>
                  <p className="text-small text-text-muted">
                    Notice version {c.notice_version} · given {formatDate(c.given_at)}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setWithdrawing(c);
                  }}
                  data-testid={`withdraw-${c.id}`}
                >
                  Withdraw
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Consent history">
        {history.length === 0 ? (
          <p className="text-body text-text-muted">No changes to your consents.</p>
        ) : (
          <ul className="divide-y divide-border">
            {history.map((c) => (
              <li
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3 text-small"
              >
                <span>
                  {c.purpose} · notice version {c.notice_version} · given {formatDate(c.given_at)}
                </span>
                <StatusChip tone="neutral">{`Withdrawn ${formatDate(c.withdrawn_at)}`}</StatusChip>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {withdrawing && (
        <WithdrawDialog
          open
          path={endpoints.privacyWithdraw}
          purpose={withdrawing.purpose}
          onCancel={() => {
            setWithdrawing(null);
          }}
          onDone={() => {
            setWithdrawing(null);
            void signOut().then(() =>
              navigate('/sign-in', {
                state: { notice: 'Your consent has been withdrawn and your account is closed.' },
              }),
            );
          }}
        />
      )}
    </div>
  );
}
