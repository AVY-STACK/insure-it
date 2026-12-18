import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { AlertIcon, CheckCircleIcon, CloseIcon, InfoIcon } from './icons';

type ToastTone = 'success' | 'error' | 'info';

interface ToastItem {
  id: number;
  tone: ToastTone;
  message: string;
}

interface ToastApi {
  success: (message: string) => void;
  error: (message: string) => void;
  info: (message: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);
const MAX_TOASTS = 3;
const SUCCESS_MS = 6000;

const toneStyle: Record<ToastTone, string> = {
  success: 'text-success-text',
  error: 'text-danger-text',
  info: 'text-info-text',
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setToasts((all) => all.filter((t) => t.id !== id));
  }, []);

  const push = useCallback(
    (tone: ToastTone, message: string) => {
      const id = nextId.current++;
      setToasts((all) => [...all.slice(-(MAX_TOASTS - 1)), { id, tone, message }]);
      // Success and info go by themselves. Errors stay until closed.
      if (tone !== 'error')
        window.setTimeout(() => {
          dismiss(id);
        }, SUCCESS_MS);
    },
    [dismiss],
  );

  const api = useMemo<ToastApi>(
    () => ({
      success: (m) => {
        push('success', m);
      },
      error: (m) => {
        push('error', m);
      },
      info: (m) => {
        push('info', m);
      },
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col gap-2 md:inset-x-auto md:right-6 md:w-96"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            data-testid="toast"
            className="pointer-events-auto flex items-start gap-3 rounded-card border border-border bg-surface p-4 text-small text-text shadow-raised"
          >
            <span className={`mt-0.5 shrink-0 ${toneStyle[t.tone]}`}>
              {t.tone === 'success' ? (
                <CheckCircleIcon />
              ) : t.tone === 'error' ? (
                <AlertIcon />
              ) : (
                <InfoIcon />
              )}
            </span>
            <p className="flex-1">{t.message}</p>
            <button
              type="button"
              aria-label="Close message"
              onClick={() => {
                dismiss(t.id);
              }}
              className="-m-2 flex h-touch w-touch shrink-0 items-center justify-center rounded-control text-text-muted"
            >
              <CloseIcon width="16" height="16" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used inside ToastProvider');
  return ctx;
}
