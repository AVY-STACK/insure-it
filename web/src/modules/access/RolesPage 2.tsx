import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { CheckboxGroup } from '@/components/CheckboxGroup';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { SelectField, TextField } from '@/components/Field';
import { ErrorState, LoadingState } from '@/components/states';
import { useToast } from '@/components/Toast';
import { UnsavedChangesDialog, useUnsavedChangesGuard } from '@/components/unsaved';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import type { PermissionOut, RoleOut } from '@/lib/api/models';
import { useIsPhone } from '@/lib/useIsPhone';

interface Draft {
  permissions: string[];
  plant_scoped: boolean;
}
type Drafts = Record<string, Draft>;

const toDrafts = (roles: RoleOut[]): Drafts =>
  Object.fromEntries(
    roles.map((r) => [r.id, { permissions: [...r.permissions], plant_scoped: r.plant_scoped }]),
  );

const same = (a: Draft, b: Draft) =>
  a.plant_scoped === b.plant_scoped &&
  a.permissions.length === b.permissions.length &&
  a.permissions.every((p) => b.permissions.includes(p));

/** The permission grid: permissions down, roles across. Fixed catalogue, so no permission can be invented. */
export function RolesPanel() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const phone = useIsPhone();
  const permissions = useQuery({
    queryKey: ['permissions'],
    queryFn: () => apiRequest<{ items: PermissionOut[] }>('/permissions'),
    staleTime: Infinity,
  });
  const roles = useQuery({
    queryKey: ['roles-grid'],
    queryFn: () => apiRequest<{ items: RoleOut[] }>('/roles'),
  });

  const [edits, setEdits] = useState<Drafts>({});
  const [chosen, setChosen] = useState<string>('');
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState('');
  const [deleting, setDeleting] = useState<RoleOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const server = useMemo(() => toDrafts(roles.data?.items ?? []), [roles.data]);
  // What is on screen: the server's value, unless the person has changed it.
  const drafts = useMemo<Drafts>(() => ({ ...server, ...edits }), [server, edits]);
  const setDrafts = (next: (all: Drafts) => Drafts) => {
    setEdits((prev) => next({ ...server, ...prev }));
  };

  const changedIds = Object.keys(drafts).filter((id) => {
    const mine = drafts[id];
    const theirs = server[id];
    return mine && theirs && !same(mine, theirs);
  });
  const dirty = changedIds.length > 0;
  const { blocker } = useUnsavedChangesGuard(dirty);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['roles-grid'] });
  const save = useMutation({
    mutationFn: async () => {
      for (const id of changedIds) {
        const d = drafts[id];
        if (!d) continue;
        await apiRequest(`/roles/${id}`, {
          method: 'PATCH',
          body: { permissions: d.permissions, plant_scoped: d.plant_scoped },
        });
      }
    },
    onSuccess: async () => {
      toast.success('Roles saved');
      setError(null);
      await refresh();
      setEdits({});
    },
    onError: (e) => {
      setError(describeError(e));
    },
  });
  const create = useMutation({
    mutationFn: () =>
      apiRequest('/roles', { method: 'POST', body: { name: newName.trim(), permissions: [] } }),
    onSuccess: async () => {
      setAdding(false);
      setNewName('');
      toast.success('Role added');
      await refresh();
    },
    onError: (e) => {
      setError(describeError(e, 'Could not add the role. Try again.'));
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiRequest(`/roles/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      setDeleting(null);
      toast.success('Role deleted');
      await refresh();
    },
    onError: (e) => {
      setError(describeError(e, 'Could not delete the role. Try again.'));
    },
  });

  if (permissions.isPending || roles.isPending) return <LoadingState label="Loading roles" />;
  if (permissions.isError || roles.isError) {
    return (
      <ErrorState
        message="Could not load roles. Check your connection and try again."
        error={permissions.error ?? roles.error}
        onRetry={() => {
          void permissions.refetch();
          void roles.refetch();
        }}
      />
    );
  }

  const roleList = roles.data.items;
  const perms = permissions.data.items;
  const toggle = (roleId: string, code: string, on: boolean) => {
    setDrafts((all) => {
      const d = all[roleId];
      if (!d) return all;
      const next = on ? [...d.permissions, code] : d.permissions.filter((p) => p !== code);
      return { ...all, [roleId]: { ...d, permissions: next } };
    });
  };
  const setScoped = (roleId: string, on: boolean) => {
    setDrafts((all) => {
      const d = all[roleId];
      return d ? { ...all, [roleId]: { ...d, plant_scoped: on } } : all;
    });
  };
  const current = roleList.find((r) => r.id === chosen) ?? roleList[0];

  return (
    <div className="flex flex-col gap-4" data-testid="roles-panel">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="secondary"
          onClick={() => {
            setError(null);
            setAdding(true);
          }}
          data-testid="add-role"
        >
          Add role
        </Button>
        <Button
          busy={save.isPending}
          disabled={!dirty}
          onClick={() => {
            save.mutate();
          }}
          data-testid="save-roles"
        >
          {save.isPending ? 'Saving' : 'Save roles'}
        </Button>
        <Button
          variant="quiet"
          disabled={!dirty}
          onClick={() => {
            setEdits({});
          }}
          data-testid="discard-roles"
        >
          Discard
        </Button>
        {!dirty && <p className="text-small text-text-muted">No changes to save.</p>}
      </div>
      {error && (
        <Banner tone="danger" role="alert" data-testid="roles-error">
          {error}
        </Banner>
      )}

      {roleList.length === 0 ? (
        <p className="text-body text-text-muted">No roles yet. Add one to start.</p>
      ) : phone && current ? (
        <div className="flex flex-col gap-4">
          <SelectField
            label="Role"
            value={current.id}
            onChange={(e) => {
              setChosen(e.target.value);
            }}
            options={roleList.map((r) => ({ value: r.id, label: r.name }))}
            data-testid="role-select"
          />
          <CheckboxGroup
            legend={`Permissions for ${current.name}`}
            options={perms.map((p) => ({
              value: p.code,
              label: p.code,
              hint:
                p.code === 'incidents.report'
                  ? `${p.description} Assigned plants only.`
                  : p.description,
            }))}
            value={drafts[current.id]?.permissions ?? []}
            onChange={(next) => {
              setDrafts((all) => ({
                ...all,
                [current.id]: {
                  permissions: next,
                  plant_scoped: all[current.id]?.plant_scoped ?? false,
                },
              }));
            }}
            data-testid="role-perms"
          />
          <label className="flex min-h-touch items-center gap-3">
            <input
              type="checkbox"
              className="h-5 w-5"
              checked={drafts[current.id]?.plant_scoped ?? false}
              onChange={(e) => {
                setScoped(current.id, e.target.checked);
              }}
            />
            Assigned plants only
          </label>
          <Button
            variant="quiet"
            onClick={() => {
              setError(null);
              setDeleting(current);
            }}
          >
            Delete role
          </Button>
        </div>
      ) : (
        <div
          className="overflow-x-auto rounded-card border border-border bg-surface"
          role="region"
          aria-label="Permission grid"
          // A scrolling region must be reachable by keyboard (WCAG 2.1.1): focusable and labelled.
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="w-full border-collapse text-left text-small" data-testid="role-grid">
            <thead className="bg-ground">
              <tr>
                <th
                  scope="col"
                  className="sticky left-0 border-b border-border bg-ground px-4 py-2 font-medium"
                >
                  Permission
                </th>
                {roleList.map((r) => (
                  <th
                    key={r.id}
                    scope="col"
                    className="border-b border-border px-4 py-2 text-center font-medium"
                  >
                    {r.name}
                    <button
                      type="button"
                      className="block w-full text-caption font-normal text-text-muted underline"
                      onClick={() => {
                        setError(null);
                        setDeleting(r);
                      }}
                      aria-label={`Delete role ${r.name}`}
                    >
                      Delete
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {perms.map((p) => (
                <tr key={p.code} className="border-b border-border">
                  <th
                    scope="row"
                    className="sticky left-0 bg-surface px-4 py-2 text-left font-normal"
                  >
                    <span className="font-medium">{p.code}</span>
                    <span className="block text-text-muted">
                      {p.description}
                      {p.code === 'incidents.report' ? ' Assigned plants only.' : ''}
                    </span>
                  </th>
                  {roleList.map((r) => (
                    <td key={r.id} className="px-4 py-1 text-center">
                      <label className="flex h-touch w-touch items-center justify-center">
                        <input
                          type="checkbox"
                          className="h-5 w-5"
                          aria-label={`${r.name}: ${p.code}`}
                          checked={drafts[r.id]?.permissions.includes(p.code) ?? false}
                          onChange={(e) => {
                            toggle(r.id, p.code, e.target.checked);
                          }}
                          data-testid={`cell-${r.name}-${p.code}`}
                        />
                      </label>
                    </td>
                  ))}
                </tr>
              ))}
              <tr>
                <th
                  scope="row"
                  className="sticky left-0 bg-surface px-4 py-2 text-left font-normal"
                >
                  <span className="font-medium">Assigned plants only</span>
                  <span className="block text-text-muted">
                    The role sees only the plants given to each person.
                  </span>
                </th>
                {roleList.map((r) => (
                  <td key={r.id} className="px-4 py-1 text-center">
                    <label className="flex h-touch w-touch items-center justify-center">
                      <input
                        type="checkbox"
                        className="h-5 w-5"
                        aria-label={`${r.name}: assigned plants only`}
                        checked={drafts[r.id]?.plant_scoped ?? false}
                        onChange={(e) => {
                          setScoped(r.id, e.target.checked);
                        }}
                        data-testid={`scoped-${r.name}`}
                      />
                    </label>
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      )}

      <ConfirmDialog
        open={adding}
        title="Add a role"
        confirmLabel="Add role"
        busyLabel="Adding"
        busy={create.isPending}
        error={error}
        confirmDisabled={newName.trim() === ''}
        onCancel={() => {
          setAdding(false);
        }}
        onConfirm={() => {
          create.mutate();
        }}
      >
        <TextField
          label="Role name"
          value={newName}
          maxLength={80}
          onChange={(e) => {
            setNewName(e.target.value);
          }}
          data-testid="role-name"
        />
      </ConfirmDialog>
      <ConfirmDialog
        open={deleting !== null}
        title={`Delete ${deleting?.name ?? 'role'}?`}
        confirmLabel="Delete role"
        busyLabel="Deleting"
        destructive
        busy={remove.isPending}
        error={error}
        onCancel={() => {
          setDeleting(null);
        }}
        onConfirm={() => {
          if (deleting) remove.mutate(deleting.id);
        }}
      >
        A role that people still hold cannot be deleted.
      </ConfirmDialog>
      <UnsavedChangesDialog blocker={blocker} />
    </div>
  );
}
