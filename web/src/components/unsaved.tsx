import { useCallback, useEffect, useRef } from 'react';
import { useBlocker } from 'react-router-dom';
import type { Blocker } from 'react-router-dom';
import { Button } from './Button';
import { Dialog } from './Dialog';

/**
 * Warns before leaving a form with unsaved changes: in-app navigation shows our dialog, closing the
 * tab shows the browser's own. Call `leaveNow()` right before navigating away after a save.
 */
export function useUnsavedChangesGuard(dirty: boolean) {
  const bypass = useRef(false);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !bypass.current && currentLocation.pathname !== nextLocation.pathname,
  );

  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      window.removeEventListener('beforeunload', onBeforeUnload);
    };
  }, [dirty]);

  const leaveNow = useCallback(() => {
    bypass.current = true;
  }, []);
  return { blocker, leaveNow };
}

export function UnsavedChangesDialog({ blocker }: { blocker: Blocker }) {
  return (
    <Dialog
      open={blocker.state === 'blocked'}
      title="Leave without saving?"
      onClose={() => {
        if (blocker.state === 'blocked') blocker.reset();
      }}
      data-testid="unsaved-dialog"
      actions={
        <>
          <Button
            variant="secondary"
            onClick={() => {
              if (blocker.state === 'blocked') blocker.proceed();
            }}
            data-testid="unsaved-leave"
          >
            Leave without saving
          </Button>
          <Button
            onClick={() => {
              if (blocker.state === 'blocked') blocker.reset();
            }}
            data-testid="unsaved-keep"
          >
            Keep editing
          </Button>
        </>
      }
    >
      Your changes on this page will be lost.
    </Dialog>
  );
}
