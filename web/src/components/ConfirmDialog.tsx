import type { ReactNode } from 'react';
import { Button } from './Button';
import { Dialog } from './Dialog';

/** Question as the title, what happens as the body, buttons that name the action. */
export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  busyLabel,
  cancelLabel = 'Cancel',
  destructive = false,
  busy = false,
  error,
  onConfirm,
  onCancel,
  confirmDisabled = false,
  'data-testid': testId,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  busyLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
  confirmDisabled?: boolean;
  'data-testid'?: string;
}) {
  return (
    <Dialog
      open={open}
      title={title}
      onClose={onCancel}
      data-testid={testId}
      closeOnBackdrop={!busy}
      actions={
        <>
          <Button variant="secondary" onClick={onCancel} data-testid="confirm-cancel">
            {cancelLabel}
          </Button>
          <Button
            variant={destructive ? 'destructive' : 'primary'}
            busy={busy}
            disabled={confirmDisabled}
            onClick={onConfirm}
            data-testid="confirm-ok"
          >
            {busy ? busyLabel : confirmLabel}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {children}
        {error && (
          <p
            role="alert"
            className="rounded-control bg-danger-bg p-3 text-small text-text"
            data-testid="confirm-error"
          >
            {error}
          </p>
        )}
      </div>
    </Dialog>
  );
}
