import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { TextAreaField, TextField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { StatusChip } from '@/components/StatusChip';
import { useClientTable } from '@/components/table-state';
import type { Column } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import type { NoticeOut } from '@/lib/api/models';
import { formatDate } from '@/lib/format';
import { CLAIMS_PURPOSE } from '@/lib/useConsent';

export const PLACEHOLDER_TEXT = 'To be approved by AVY legal';

export type NoticeStatus = 'Draft' | 'Current' | 'Earlier';

/** Draft until published; Current is the newest published version of its purpose; older ones are Earlier. */
export function noticeStatus(n: NoticeOut, all: NoticeOut[]): NoticeStatus {
  if (!n.published) return 'Draft';
  const newest = Math.max(
    ...all.filter((o) => o.published && o.purpose === n.purpose).map((o) => o.version),
  );
  return n.version === newest ? 'Current' : 'Earlier';
}

type Edit =
  | { kind: 'new' }
  | { kind: 'edit'; notice: NoticeOut }
  | { kind: 'publish'; notice: NoticeOut }
  | null;

export function ConsentNoticesPage() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const notices = useQuery({
    queryKey: ['consent-notices', 'platform'],
    queryFn: () => apiRequest<{ items: NoticeOut[] }>('/consent-notices'),
  });
  const [edit, setEdit] = useState<Edit>(null);
  const [purpose, setPurpose] = useState(CLAIMS_PURPOSE);
  const [text, setText] = useState('');
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);

  const items = notices.data?.items ?? [];
  const close = () => {
    setEdit(null);
    setError(null);
    setFieldError(undefined);
  };
  const save = useMutation({
    mutationFn: () =>
      edit?.kind === 'edit'
        ? apiRequest(`/consent-notices/${edit.notice.id}`, {
            method: 'PATCH',
            body: { text: text.trim() },
          })
        : apiRequest('/consent-notices', {
            method: 'POST',
            body: { purpose: purpose.trim(), text: text.trim() },
          }),
    onSuccess: async () => {
      toast.success('Notice saved');
      close();
      await queryClient.invalidateQueries({ queryKey: ['consent-notices'] });
    },
    onError: (e) => {
      setError(describeError(e));
    },
  });
  const publish = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/consent-notices/${id}/publish`, { method: 'POST', body: {} }),
    onSuccess: async () => {
      toast.success('Notice published');
      close();
      await queryClient.invalidateQueries({ queryKey: ['consent-notices'] });
      await queryClient.invalidateQueries({ queryKey: ['platform-overview'] });
    },
    onError: (e) => {
      setError(describeError(e, 'Could not publish. Try again.'));
    },
  });

  const columns: Column<NoticeOut>[] = [
    {
      id: 'version',
      header: 'Version',
      cell: (n) => n.version,
      sortValue: (n) => n.version,
      align: 'right',
    },
    { id: 'purpose', header: 'Purpose', cell: (n) => n.purpose },
    { id: 'from', header: 'Effective from', cell: (n) => formatDate(n.effective_from) },
    {
      id: 'status',
      header: 'Status',
      cell: (n) => {
        const s = noticeStatus(n, items);
        return (
          <StatusChip tone={s === 'Current' ? 'success' : s === 'Draft' ? 'warning' : 'neutral'}>
            {s}
          </StatusChip>
        );
      },
    },
    {
      id: 'actions',
      header: 'Actions',
      cell: (n) =>
        n.published ? null : (
          <span className="flex gap-1">
            <Button
              variant="quiet"
              aria-label={`Edit version ${String(n.version)}`}
              onClick={() => {
                setText(n.text);
                setEdit({ kind: 'edit', notice: n });
              }}
              data-testid={`edit-notice-${String(n.version)}`}
            >
              Edit
            </Button>
            <Button
              variant="quiet"
              aria-label={`Publish version ${String(n.version)}`}
              onClick={() => {
                setEdit({ kind: 'publish', notice: n });
              }}
              data-testid={`publish-notice-${String(n.version)}`}
            >
              Publish
            </Button>
          </span>
        ),
    },
  ];
  const table = useClientTable({
    rows: items,
    columns,
    initialSort: { id: 'version', dir: 'desc' },
  });
  const placeholder = edit?.kind === 'publish' && edit.notice.text.includes(PLACEHOLDER_TEXT);

  return (
    <>
      <PageHeader title="Consent notices" />
      <DataTable
        noun="notices"
        nounSingular="notice"
        testId="notices-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(n) => n.id}
        state={table.state}
        onStateChange={table.setState}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={notices.isFetching}
        error={notices.error}
        onRetry={() => void notices.refetch()}
        empty={{ title: 'No notices yet', description: 'Add the first notice.' }}
        actions={
          <Button
            onClick={() => {
              setPurpose(CLAIMS_PURPOSE);
              setText('');
              setEdit({ kind: 'new' });
            }}
            data-testid="new-notice"
          >
            New version
          </Button>
        }
      />
      <ConfirmDialog
        open={edit?.kind === 'new' || edit?.kind === 'edit'}
        title={
          edit?.kind === 'edit' ? `Edit version ${String(edit.notice.version)}` : 'New version'
        }
        confirmLabel="Save notice"
        busyLabel="Saving"
        busy={save.isPending}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (!text.trim()) {
            setFieldError('Enter the notice text.');
            return;
          }
          setFieldError(undefined);
          save.mutate();
        }}
        data-testid="notice-dialog"
      >
        <div className="flex flex-col gap-4">
          {edit?.kind === 'new' && (
            <TextField
              label="Purpose"
              value={purpose}
              onChange={(e) => {
                setPurpose(e.target.value);
              }}
              data-testid="notice-purpose"
            />
          )}
          <TextAreaField
            label="Text"
            rows={8}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
            }}
            error={fieldError}
            data-testid="notice-text"
          />
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={edit?.kind === 'publish'}
        title={`Publish version ${edit?.kind === 'publish' ? String(edit.notice.version) : ''}?`}
        confirmLabel="Publish notice"
        busyLabel="Publishing"
        busy={publish.isPending}
        confirmDisabled={placeholder}
        error={error}
        onCancel={close}
        onConfirm={() => {
          if (edit?.kind === 'publish') publish.mutate(edit.notice.id);
        }}
        data-testid="publish-dialog"
      >
        {placeholder ? (
          <p role="alert" data-testid="placeholder-warning">
            Replace the placeholder text before you publish.
          </p>
        ) : (
          <p>People will be shown this text from today. It cannot be edited after that.</p>
        )}
      </ConfirmDialog>
    </>
  );
}
