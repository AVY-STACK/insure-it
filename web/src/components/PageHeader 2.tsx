import type { ReactNode } from 'react';
import { PageHeading } from './PageHeading';

export function PageHeader({
  title,
  actions,
  intro,
}: {
  title: string;
  actions?: ReactNode;
  intro?: ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageHeading>{title}</PageHeading>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {intro && <p className="text-body text-text-muted">{intro}</p>}
    </div>
  );
}
