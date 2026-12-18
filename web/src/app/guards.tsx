import type { ReactNode } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { LoadingState } from '@/components/states';
import { PageHeading } from '@/components/PageHeading';
import { useAuth } from '@/modules/auth/AuthProvider';
import { AppShell } from './AppShell';
import { canSee, companyScreensAvailable } from './navModel';
import { HOME_BY_TIER } from './routes';
import type { RouteDef } from './routes';

/** Anyone not signed in goes to sign-in. Everyone else gets the shell. */
export function RequireSignedIn() {
  const { status } = useAuth();
  if (status === 'loading') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-ground">
        <LoadingState label="Loading Insure-IT" />
      </div>
    );
  }
  if (status === 'anonymous') return <Navigate to="/sign-in" replace />;
  return <AppShell />;
}

export function NotFoundState() {
  const { user } = useAuth();
  return (
    <div className="flex flex-col items-start gap-4" data-testid="not-found">
      <PageHeading>We could not find this page</PageHeading>
      <p className="text-body text-text-muted">
        We could not find this page. It may have been removed, or you may not have access.
      </p>
      <Link
        to={user ? HOME_BY_TIER[user.tier] : '/sign-in'}
        className="inline-flex min-h-touch items-center rounded-control bg-brand px-4 font-medium text-on-brand hover:bg-brand-hover"
      >
        Go to dashboard
      </Link>
    </div>
  );
}

/** Keeps a tier out of another tier's screens. The server enforces the same rules. */
export function RouteGuard({ route, children }: { route: RouteDef; children: ReactNode }) {
  const { user, activeCompany } = useAuth();
  if (!user) return null;

  if (route.area === 'group' && user.tier !== 'group')
    return <Navigate to={HOME_BY_TIER[user.tier]} replace />;
  if (route.area === 'platform' && user.tier !== 'platform')
    return <Navigate to={HOME_BY_TIER[user.tier]} replace />;

  if (route.area === 'company' && route.id !== 'C15' && route.id !== 'C16') {
    if (!companyScreensAvailable(user, activeCompany !== null)) {
      if (user.tier === 'group') {
        return (
          <div className="flex flex-col gap-3" data-testid="choose-company">
            <PageHeading>Choose a company</PageHeading>
            <p className="text-body text-text-muted">
              Pick a company in the top bar to open its screens.
            </p>
          </div>
        );
      }
      return <Navigate to={HOME_BY_TIER[user.tier]} replace />;
    }
    if (!canSee(route, user)) return <NotFoundState />;
  }
  return <>{children}</>;
}
