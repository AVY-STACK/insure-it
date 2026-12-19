import { useEffect } from 'react';
import type { ReactNode } from 'react';
import { NotBuiltState } from '@/components/states';
import { PageHeading } from '@/components/PageHeading';
import type { RouteDef } from './routes';

/** Sets "{Page} · Insure-IT" as the tab title. */
export function Titled({ title, children }: { title: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · Insure-IT`;
  }, [title]);
  return <>{children}</>;
}

/** Honest placeholder for a screen that is on the route table but not built yet. */
export function NotBuiltPage({ route }: { route: RouteDef }) {
  return (
    <div className="flex flex-col gap-4" data-testid={`screen-${route.id}`}>
      <PageHeading>{route.title}</PageHeading>
      <NotBuiltState title={route.title} />
    </div>
  );
}
