import { useState } from 'react';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { DataTable } from '@/components/DataTable';
import { Dialog } from '@/components/Dialog';
import { TextField } from '@/components/Field';
import { StatusChip } from '@/components/StatusChip';
import type { Column } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiDownload, apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { useServerList } from '@/lib/api/lists';
import type { Page } from '@/lib/api/lists';
import type { AuditOut } from '@/lib/api/models';
import { formatDateTime, istLocalToIso } from '@/lib/format';
import { useAuth } from '@/modules/auth/AuthProvider';

const ACTION_PATTERN = /^[a-z_.]*$/;
const ENTITY_PATTERN = /^[a-z_]*$/;

const short = (id: string | null) => (id ? id.slice(0, 8) : 'None');

/** The audit log: read only, filterable, exportable. Visibility is decided by the API (spec 4.7). */
export function AuditPanel() {
  const { user } = useAuth();
  const toast = useToast();
  const [since, setSince] = useState('');
  const [until, setUntil] = useState('');
  const [action, setAction] = useState('');
  const [entity, setEntity] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [detail, setDetail] = useState<AuditOut | null>(null);
  const [exporting, setExporting] = useState(false);

  const list = useServerList<AuditOut>({
    key: ['audit'],
    fetchPage: (cursor, state) =>
      apiRequest<Page<AuditOut>>('/audit-log', {
        query: { limit: 50, cursor: cursor ?? undefined, ...state.filters },
      }),
  });

  const filterQuery = (): Record<string, string> | null => {
    if (!ACTION_PATTERN.test(action)) {
      setProblem('Action can use lower-case letters, dots and underscores only.');
      return null;
    }
    if (!ENTITY_PATTERN.test(entity)) {
      setProblem('Record type can use lower-case letters and underscores only.');
      return null;
    }
    setProblem(null);
    const q: Record<string, string> = {};
    if (since) q.since = istLocalToIso(`${since}T00:00`);
    if (until) q.until = istLocalToIso(`${until}T23:59`);
    if (action) q.action = action;
    if (entity) q.entity_type = entity;
    return q;
  };

  const columns: Column<AuditOut>[] = [
    {
      id: 'when',
      header: 'When',
      cell: (a) => (
        <button
          type="button"
          className="text-left text-brand underline hover:text-brand-hover"
          onClick={() => {
            setDetail(a);
          }}
          data-testid={`audit-row-${a.id}`}
        >
          {formatDateTime(a.at)}
        </button>
      ),
    },
    {
      id: 'who',
      header: 'Who',
      cell: (a) => (
        <span className="flex flex-wrap items-center gap-2">
          {a.actor_tier ?? 'System'} {short(a.actor_id)}
          {a.support_session && <StatusChip tone="warning">Support</StatusChip>}
        </span>
      ),
    },
    { id: 'action', header: 'Action', cell: (a) => a.action },
    { id: 'record', header: 'Record', cell: (a) => `${a.entity_type} ${short(a.entity_id)}` },
  ];

  const exportFile = async () => {
    const q = filterQuery();
    if (!q) return;
    setExporting(true);
    toast.info('Preparing your file');
    try {
      await apiDownload('/audit-log/export', q, 'audit-log.xlsx');
      toast.success('Excel file downloaded');
    } catch (e) {
      toast.error(describeError(e, 'Could not export. Try again.'));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <form
        noValidate
        className="flex flex-wrap items-start gap-3"
        aria-label="Audit log filters"
        onSubmit={(e) => {
          e.preventDefault();
          const q = filterQuery();
          if (q) list.setState({ ...list.state, filters: q, page: 0 });
        }}
      >
        <div className="w-40">
          <TextField
            label="From"
            type="date"
            value={since}
            onChange={(e) => {
              setSince(e.target.value);
            }}
            data-testid="audit-since"
          />
        </div>
        <div className="w-40">
          <TextField
            label="To"
            type="date"
            value={until}
            onChange={(e) => {
              setUntil(e.target.value);
            }}
            data-testid="audit-until"
          />
        </div>
        <div className="w-48">
          <TextField
            label="Action"
            value={action}
            placeholder="users.create"
            onChange={(e) => {
              setAction(e.target.value.trim());
            }}
            data-testid="audit-action"
          />
        </div>
        <div className="w-44">
          <TextField
            label="Record type"
            value={entity}
            placeholder="users"
            onChange={(e) => {
              setEntity(e.target.value.trim());
            }}
            data-testid="audit-entity"
          />
        </div>
        <div className="mt-6 flex gap-2">
          <Button type="submit" variant="secondary" data-testid="audit-apply">
            Apply filters
          </Button>
          <Button
            variant="secondary"
            busy={exporting}
            onClick={() => void exportFile()}
            data-testid="audit-export"
          >
            {exporting ? 'Exporting' : 'Export to Excel'}
          </Button>
        </div>
      </form>
      {problem && (
        <Banner tone="danger" role="alert">
          {problem}
        </Banner>
      )}
      <DataTable
        noun="entries"
        nounSingular="entry"
        testId="audit-table"
        columns={columns}
        rows={list.rows}
        rowKey={(a) => a.id}
        state={list.state}
        onStateChange={list.setState}
        hasPrev={list.hasPrev}
        hasNext={list.hasNext}
        loading={list.loading}
        error={list.error}
        onRetry={list.refetch}
        empty={{
          title: 'No entries yet',
          description:
            user?.tier === 'platform'
              ? 'Platform actions show here.'
              : 'Actions in your scope show here.',
          action: undefined,
        }}
      />
      <Dialog
        open={detail !== null}
        size="form"
        title="Audit entry"
        onClose={() => {
          setDetail(null);
        }}
        actions={
          <Button
            onClick={() => {
              setDetail(null);
            }}
          >
            Close
          </Button>
        }
        data-testid="audit-detail"
      >
        {detail && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-small">
            <dt className="text-text-muted">When</dt>
            <dd>{formatDateTime(detail.at)}</dd>
            <dt className="text-text-muted">Action</dt>
            <dd>{detail.action}</dd>
            <dt className="text-text-muted">Record</dt>
            <dd>
              {detail.entity_type} {short(detail.entity_id)}
            </dd>
            <dt className="text-text-muted">Before</dt>
            <dd>
              <pre className="overflow-x-auto whitespace-pre-wrap">
                {detail.before ? JSON.stringify(detail.before, null, 2) : 'Not set'}
              </pre>
            </dd>
            <dt className="text-text-muted">After</dt>
            <dd>
              <pre className="overflow-x-auto whitespace-pre-wrap">
                {detail.after ? JSON.stringify(detail.after, null, 2) : 'Not set'}
              </pre>
            </dd>
          </dl>
        )}
      </Dialog>
    </div>
  );
}
