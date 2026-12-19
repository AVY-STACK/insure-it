import { useEffect, useId, useRef } from 'react';
import type { ReactNode } from 'react';

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  /** Buttons. Name the action; put the safe choice first for a destructive dialog. */
  actions?: ReactNode;
  size?: 'confirm' | 'form';
  /** A dialog with typed input must not close on a backdrop click. */
  closeOnBackdrop?: boolean;
  'data-testid'?: string;
}

/** Native <dialog>: focus trap, Esc, inert background and focus return come from the browser. */
export function Dialog({
  open,
  onClose,
  title,
  children,
  actions,
  size = 'confirm',
  closeOnBackdrop = true,
  'data-testid': testId,
}: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  // dialog.close() fires a close event too; only a close the person caused should reach onClose.
  const closedByProp = useRef(false);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) {
      closedByProp.current = true;
      dialog.close();
    }
  }, [open]);

  return (
    // The dialog element handles Escape itself; the click handler only adds backdrop dismissal.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/click-events-have-key-events
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      data-testid={testId}
      onClose={() => {
        if (closedByProp.current) {
          closedByProp.current = false;
          return;
        }
        onClose();
      }}
      onClick={(event) => {
        if (closeOnBackdrop && event.target === event.currentTarget) onClose();
      }}
      className={`m-auto w-[calc(100%-2rem)] rounded-card border border-border bg-surface p-0 text-text shadow-raised backdrop:bg-scrim ${size === 'form' ? 'max-w-2xl' : 'max-w-md'}`}
    >
      {open && (
        <div className="flex flex-col gap-4 p-6">
          <h2 id={titleId} className="text-heading font-semibold">
            {title}
          </h2>
          <div className="text-body">{children}</div>
          {actions && <div className="flex flex-wrap justify-end gap-3">{actions}</div>}
        </div>
      )}
    </dialog>
  );
}
