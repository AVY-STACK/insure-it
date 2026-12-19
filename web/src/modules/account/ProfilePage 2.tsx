import { useMutation } from '@tanstack/react-query';
import { useSaveThemePreference } from '@/app/ThemeToggle';
import { useTheme } from '@/app/ThemeProvider';
import { Card } from '@/components/Card';
import { PageHeader } from '@/components/PageHeader';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { ThemePreference } from '@/lib/api/models';
import { scopeLabel } from '@/app/navModel';
import { useAuth } from '@/modules/auth/AuthProvider';

const THEMES: { value: ThemePreference; label: string }[] = [
  { value: 'system', label: 'Match my device' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
];

export function ProfilePage() {
  const { user, activeCompany, reloadUser } = useAuth();
  const { preference } = useTheme();
  const choose = useSaveThemePreference();
  const toast = useToast();
  const emailPref = useMutation({
    mutationFn: (on: boolean) =>
      apiRequest(endpoints.mePreferences, { method: 'PATCH', body: { email_notifications: on } }),
    onSuccess: () => reloadUser(),
    onError: () => {
      toast.error('Could not save your choice. Try again.');
    },
  });
  if (!user) return null;
  const tier = { platform: 'Platform', group: 'Group', company: 'Company' }[user.tier];

  return (
    <div className="flex max-w-180 flex-col gap-6">
      <PageHeader title="My profile" />
      <Card title="Details">
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-body">
          <dt className="text-text-muted">Name</dt>
          <dd data-testid="profile-name">{user.name}</dd>
          <dt className="text-text-muted">Signed in as</dt>
          <dd>{tier}</dd>
          <dt className="text-text-muted">Scope</dt>
          <dd>{scopeLabel(user, activeCompany)}</dd>
        </dl>
        <p className="mt-3 text-small text-text-muted">Ask your admin to correct these.</p>
      </Card>
      <Card title="What you can do">
        {user.is_admin && <p className="mb-2 text-body">You are an admin.</p>}
        {user.permissions.length === 0 ? (
          <p className="text-body text-text-muted">No permissions come from roles.</p>
        ) : (
          <ul className="flex flex-wrap gap-2" aria-label="Your permissions">
            {user.permissions.map((p) => (
              <li
                key={p}
                className="rounded-pill border border-border bg-ground px-3 py-1 text-small"
              >
                {p}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Appearance">
        <fieldset className="flex flex-col gap-1">
          <legend className="sr-only">Appearance</legend>
          {THEMES.map((t) => (
            <label key={t.value} className="flex min-h-touch items-center gap-3 text-body">
              <input
                type="radio"
                name="theme"
                className="h-5 w-5"
                checked={preference === t.value}
                onChange={() => {
                  choose(t.value);
                }}
                data-testid={`theme-${t.value}`}
              />
              {t.label}
            </label>
          ))}
        </fieldset>
      </Card>
      <Card title="Notifications">
        <label className="flex min-h-touch items-center gap-3 text-body">
          <input
            type="checkbox"
            role="switch"
            className="h-5 w-5"
            checked={emailPref.isPending ? emailPref.variables : user.email_notifications}
            disabled={emailPref.isPending}
            onChange={(e) => {
              emailPref.mutate(e.target.checked);
            }}
            data-testid="email-notifications"
          />
          Email me notifications
        </label>
        <p className="text-small text-text-muted">You will still see them in Insure-IT.</p>
      </Card>
    </div>
  );
}
