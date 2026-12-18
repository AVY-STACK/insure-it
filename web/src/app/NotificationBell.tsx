import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button } from '@/components/Button';
import { BellIcon } from '@/components/icons';
import { Popover } from '@/components/Popover';
import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { AppNotification, NotificationPage } from '@/lib/api/models';
import { formatDateTime } from '@/lib/format';

export const NOTIFICATION_POLL_MS = 60_000;
const KEY = ['notifications'] as const;

/** Only in-app paths are followed. Anything else is shown as text. */
function internalLink(link: string | null): string | null {
  return link?.startsWith('/') && !link.startsWith('//') ? link : null;
}

export function NotificationBell() {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: KEY,
    queryFn: () => apiRequest<NotificationPage>(endpoints.notifications),
    refetchInterval: NOTIFICATION_POLL_MS,
  });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: KEY });
  const markRead = useMutation({
    mutationFn: (id: string) =>
      apiRequest(endpoints.notificationRead(id), { method: 'POST', body: {} }),
    onSuccess: invalidate,
  });
  const markAll = useMutation({
    mutationFn: () => apiRequest(endpoints.notificationsReadAll, { method: 'POST', body: {} }),
    onSuccess: invalidate,
  });

  // Read every field here, in this render: react-query only re-renders for fields it saw being read,
  // and the panel below renders later, inside Popover.
  const { data, isError, refetch } = query;
  const unread = data?.unread_count ?? 0;
  const name = unread > 0 ? `Notifications, ${String(unread)} unread` : 'Notifications';

  return (
    <Popover
      label={name}
      data-testid="notification-bell"
      panelClassName="w-[calc(100vw-2rem)] max-w-96 !p-0"
      trigger={
        <span className="relative flex">
          <BellIcon />
          {unread > 0 && (
            <span
              data-testid="notification-count"
              aria-hidden="true"
              className="absolute -right-3 -top-3 min-w-5 rounded-pill bg-orange px-1 text-center text-caption font-semibold text-on-accent"
            >
              {unread > 99 ? '99+' : unread}
            </span>
          )}
        </span>
      }
    >
      {(close) => (
        <div className="flex flex-col" data-testid="notification-panel">
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2">
            <h2 className="text-small font-semibold">Notifications</h2>
            {unread > 0 && (
              <Button
                variant="quiet"
                onClick={() => {
                  markAll.mutate();
                }}
                data-testid="mark-all-read"
              >
                Mark all as read
              </Button>
            )}
          </div>
          {isError ? (
            <div className="flex flex-col items-start gap-2 p-4" role="alert">
              <p className="text-small">Could not load notifications. Try again.</p>
              <Button variant="secondary" onClick={() => void refetch()}>
                Try again
              </Button>
            </div>
          ) : !data ? (
            <p role="status" className="p-4 text-small text-text-muted">
              Loading
            </p>
          ) : data.items.length === 0 ? (
            <p className="p-4 text-small text-text-muted">No notifications. All quiet.</p>
          ) : (
            <ul className="max-h-96 overflow-y-auto">
              {data.items.map((n) => (
                <NotificationRow
                  key={n.id}
                  n={n}
                  onOpen={() => {
                    if (!n.read_at) markRead.mutate(n.id);
                    close();
                  }}
                />
              ))}
            </ul>
          )}
        </div>
      )}
    </Popover>
  );
}

function NotificationRow({ n, onOpen }: { n: AppNotification; onOpen: () => void }) {
  const link = internalLink(n.link);
  const content = (
    <>
      <span className="flex items-center gap-2">
        {!n.read_at && (
          <span className="rounded-pill bg-info-bg px-2 text-caption font-medium text-info-text">
            Unread
          </span>
        )}
        <span className={`text-small ${n.read_at ? 'font-normal' : 'font-semibold'}`}>
          {n.title}
        </span>
      </span>
      <span className="text-small text-text-muted">{n.body}</span>
      <span className="text-caption text-text-muted">{formatDateTime(n.created_at)}</span>
    </>
  );
  const cls = 'flex min-h-touch w-full flex-col gap-1 px-4 py-3 text-left hover:bg-brand-subtle';
  return (
    <li className="border-b border-border last:border-b-0" data-testid="notification-item">
      {link ? (
        <Link to={link} onClick={onOpen} className={cls}>
          {content}
        </Link>
      ) : (
        <button type="button" onClick={onOpen} className={cls}>
          {content}
        </button>
      )}
    </li>
  );
}
