import { useState } from 'react';
import { Button } from '@/components/Button';
import { ShieldIcon } from '@/components/icons';
import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import { formatDateTime } from '@/lib/format';
import { useAuth } from '@/modules/auth/AuthProvider';

/** Platform users inside a grant. Sticky, never dismissable. */
export function SupportBanner() {
  const { user, reloadUser } = useAuth();
  const [busy, setBusy] = useState(false);
  const session = user?.support_session;
  if (user?.tier !== 'platform' || !session) return null;
  const mode = session.mode === 'read_only' ? 'Read only' : 'Read and edit';
  return (
    <div
      role="status"
      data-testid="support-banner"
      className="sticky top-0 z-30 flex flex-wrap items-center gap-3 bg-warning-bg px-4 py-2 text-small text-text"
    >
      <ShieldIcon className="shrink-0 text-warning-text" />
      <p className="flex-1">
        Support session: {session.company_name} · {mode} · ends {formatDateTime(session.ends_at)}
      </p>
      <Button
        variant="secondary"
        busy={busy}
        data-testid="leave-session"
        onClick={() => {
          setBusy(true);
          void apiRequest(endpoints.supportSessionLeave, { method: 'POST', body: {} })
            .then(reloadUser)
            .finally(() => {
              setBusy(false);
            });
        }}
      >
        {busy ? 'Leaving' : 'Leave session'}
      </Button>
    </div>
  );
}
