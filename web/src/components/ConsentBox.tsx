import { Banner } from './Banner';
import type { Consent } from '@/lib/useConsent';

/**
 * Shows the published notice and an unticked checkbox. Hidden (not just collapsed) until `visible`,
 * and announced when it appears. Parent unticks it by calling `consent.reset()` when a personal
 * field changes after ticking.
 */
export function ConsentBox({ consent, visible = true }: { consent: Consent; visible?: boolean }) {
  if (!visible) return null;
  return (
    <div role="status" data-testid="consent-box">
      {consent.state === 'missing' ? (
        <Banner tone="danger" data-testid="consent-missing">
          Personal details cannot be saved yet. AVY has not published the consent notice.
        </Banner>
      ) : consent.state === 'loading' ? (
        <p className="text-small text-text-muted">Loading the consent notice</p>
      ) : consent.state === 'error' || !consent.notice ? (
        <Banner tone="danger">
          Could not load the consent notice.{' '}
          <button type="button" className="font-medium underline" onClick={consent.refetch}>
            Try again
          </button>
        </Banner>
      ) : (
        <fieldset className="flex flex-col gap-3 rounded-card border border-border bg-surface p-4">
          <legend className="px-1 text-small font-medium">Consent</legend>
          <p className="text-caption text-text-muted">Notice version {consent.notice.version}</p>
          <p className="whitespace-pre-wrap text-small text-text" data-testid="consent-text">
            {consent.notice.text}
          </p>
          <label className="flex min-h-touch items-center gap-3 text-body">
            <input
              type="checkbox"
              className="h-5 w-5 shrink-0"
              checked={consent.checked}
              onChange={(e) => {
                consent.setChecked(e.target.checked);
              }}
              data-testid="consent-checkbox"
            />
            I consent to this notice for the details on this form
          </label>
        </fieldset>
      )}
    </div>
  );
}
