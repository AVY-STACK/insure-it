import type { ReactNode } from 'react';
import { ProfessorSure } from './brand';
import { Button } from './Button';
import { SpinnerIcon } from './icons';
import type { ApiError } from '@/lib/api/problem';

/** Professor Sure appears for empty and good-news states only, never for errors. */
export function EmptyState({
  title,
  description,
  action,
  showSure = true,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  showSure?: boolean;
}) {
  return (
    <div
      className="flex flex-col items-center gap-3 px-4 py-8 text-center"
      data-testid="empty-state"
    >
      {showSure && <ProfessorSure className="h-[120px] md:h-40" />}
      <h2 className="text-heading font-semibold text-text">{title}</h2>
      {description && <p className="max-w-prose text-body text-text-muted">{description}</p>}
      {action}
    </div>
  );
}

export function LoadingState({ label = 'Loading' }: { label?: string }) {
  return (
    <div
      role="status"
      aria-busy="true"
      className="flex items-center justify-center gap-2 p-8 text-text-muted"
      data-testid="loading-state"
    >
      <SpinnerIcon />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({
  message,
  error,
  onRetry,
}: {
  message: string;
  error?: ApiError | Error | null;
  onRetry?: () => void;
}) {
  const requestId = error && 'requestId' in error ? error.requestId : undefined;
  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-3 rounded-card border border-border bg-danger-bg p-6 text-center text-text"
      data-testid="error-state"
    >
      <p className="text-body">{message}</p>
      {requestId && <p className="text-small text-text-muted">Reference: {requestId}</p>}
      {onRetry && (
        <Button variant="secondary" onClick={onRetry} data-testid="error-retry">
          Try again
        </Button>
      )}
    </div>
  );
}

/** Honest placeholder for a screen the build has not reached yet. Never fake data. */
export function NotBuiltState({ title }: { title: string }) {
  return (
    <div
      className="rounded-card border border-border bg-surface p-6 text-text"
      data-testid="not-built"
    >
      <h2 className="text-heading font-semibold">{title} is not built yet</h2>
      <p className="mt-2 text-body text-text-muted">
        Nothing is shown here until it is built, so there is no sample data.
      </p>
    </div>
  );
}
