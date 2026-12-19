import { useCallback, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiRequest } from './api/client';
import type { ConsentIn, NoticeOut } from './api/models';
import { todayIst } from './format';

/** The purpose the API records for people who work on claims (api/app/modules/privacy/service.py). */
export const CLAIMS_PURPOSE = 'run_insurance_claims';

export type ConsentState = 'loading' | 'error' | 'missing' | 'ready';

/** The newest notice for a purpose that is published and already in force. */
export function currentNotice(
  notices: NoticeOut[],
  purpose: string,
  today: string,
): NoticeOut | null {
  const live = notices.filter(
    (n) =>
      n.purpose === purpose &&
      n.published &&
      n.effective_from !== null &&
      n.effective_from <= today,
  );
  return live.reduce<NoticeOut | null>(
    (best, n) => (best && best.version > n.version ? best : n),
    null,
  );
}

/** Shared by every form that creates or changes personal data. The box starts unticked, always. */
export function useConsent(purpose: string = CLAIMS_PURPOSE) {
  const query = useQuery({
    queryKey: ['consent-notices'],
    queryFn: () => apiRequest<{ items: NoticeOut[] }>('/consent-notices'),
    staleTime: 60_000,
  });
  const [checked, setChecked] = useState(false);
  const notice = query.data ? currentNotice(query.data.items, purpose, todayIst()) : null;
  const state: ConsentState = query.isPending
    ? 'loading'
    : query.isError
      ? 'error'
      : notice
        ? 'ready'
        : 'missing';
  const payload: ConsentIn | undefined =
    checked && notice ? { notice_version: notice.version, purpose } : undefined;

  return {
    notice,
    state,
    checked,
    setChecked,
    reset: useCallback(() => {
      setChecked(false);
    }, []),
    /** What to send with the save, or undefined while the box is unticked. */
    payload,
    /** Why Save is off, in words, or null when it may go ahead. */
    blockReason:
      state === 'missing'
        ? 'Personal details cannot be saved yet.'
        : state === 'ready' && !checked
          ? 'Tick the consent box to save.'
          : state === 'loading' || state === 'error'
            ? 'Waiting for the consent notice.'
            : null,
    refetch: () => void query.refetch(),
  };
}

export type Consent = ReturnType<typeof useConsent>;
