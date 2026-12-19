import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { TextField } from '@/components/Field';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';

export const WITHDRAW_WORD = 'WITHDRAW';

export interface WithdrawResult {
  anonymised: boolean;
  deferred?: boolean;
}

/**
 * Withdrawing consent for "run insurance claims" anonymises the person. Claim and policy history
 * stay. Used by My privacy (own) and by a Company Admin acting for someone ("onBehalfOf").
 */
export function WithdrawDialog({
  open,
  path,
  purpose,
  onBehalfOf,
  onCancel,
  onDone,
}: {
  open: boolean;
  path: string;
  purpose: string;
  onBehalfOf?: string;
  onCancel: () => void;
  onDone: (result: WithdrawResult) => void;
}) {
  const [typed, setTyped] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const withdraw = useMutation({
    mutationFn: () =>
      apiRequest<WithdrawResult>(path, {
        method: 'POST',
        body: { purpose, reason: reason.trim() || undefined },
      }),
    onSuccess: (result) => {
      setTyped('');
      setReason('');
      onDone(result);
    },
    onError: (e) => {
      setError(describeError(e, 'Could not withdraw consent. Try again.'));
    },
  });

  return (
    <ConfirmDialog
      open={open}
      title="Withdraw consent?"
      confirmLabel="Withdraw consent"
      busyLabel="Withdrawing"
      cancelLabel={onBehalfOf ? 'Cancel' : 'Keep my account'}
      destructive
      busy={withdraw.isPending}
      error={error}
      confirmDisabled={typed !== WITHDRAW_WORD}
      onCancel={() => {
        setError(null);
        setTyped('');
        onCancel();
      }}
      onConfirm={() => {
        setError(null);
        withdraw.mutate();
      }}
      data-testid="withdraw-dialog"
    >
      {onBehalfOf && (
        <p className="font-medium" data-testid="withdraw-for">
          You are doing this for {onBehalfOf}.
        </p>
      )}
      <ul className="list-disc pl-5 text-small">
        <li>
          {onBehalfOf ? 'Their' : 'Your'} name, email and phone will be replaced with an anonymous
          ID.
        </li>
        <li>{onBehalfOf ? 'Their' : 'Your'} sign-in will close straight away.</li>
        <li>
          Policies and claims {onBehalfOf ? 'they' : 'you'} worked on will stay, without{' '}
          {onBehalfOf ? 'their' : 'your'} details.
        </li>
        <li>This cannot be undone.</li>
      </ul>
      {onBehalfOf && (
        <TextField
          label="Reason"
          optional
          value={reason}
          maxLength={500}
          onChange={(e) => {
            setReason(e.target.value);
          }}
          data-testid="withdraw-reason"
        />
      )}
      <TextField
        label={`Type ${WITHDRAW_WORD} to confirm`}
        value={typed}
        autoComplete="off"
        spellCheck={false}
        onChange={(e) => {
          setTyped(e.target.value);
        }}
        data-testid="withdraw-confirm-input"
      />
    </ConfirmDialog>
  );
}
