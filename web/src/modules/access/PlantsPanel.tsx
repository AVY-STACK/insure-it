import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { Dialog } from '@/components/Dialog';
import { TextField } from '@/components/Field';
import { useClientTable } from '@/components/table-state';
import type { Column } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { useAllPages } from '@/lib/api/lists';
import type { PlantOut, StorageOut } from '@/lib/api/models';
import { focusFirstInvalid } from '@/lib/forms';

const plantSchema = z.object({
  erp_plant_code: z
    .string()
    .trim()
    .min(1, 'Enter the plant code.')
    .max(20, 'Use 20 characters or fewer.'),
  name: z.string().trim().min(1, 'Enter a name.').max(200),
  address: z.string().trim().max(500),
});
type PlantValues = z.infer<typeof plantSchema>;

function PlantDialog({ plant, onClose }: { plant: PlantOut | 'new'; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const existing = plant === 'new' ? null : plant;
  const [error, setError] = useState<string | null>(null);
  const form = useForm<PlantValues>({
    resolver: zodResolver(plantSchema),
    defaultValues: {
      erp_plant_code: existing?.erp_plant_code ?? '',
      name: existing?.name ?? '',
      address: existing?.address ?? '',
    },
    shouldFocusError: false,
  });
  const save = useMutation({
    mutationFn: (v: PlantValues) =>
      existing
        ? apiRequest(`/plants/${existing.id}`, {
            method: 'PATCH',
            body: { name: v.name, address: v.address || null },
          })
        : apiRequest('/plants', {
            method: 'POST',
            body: {
              erp_plant_code: v.erp_plant_code,
              name: v.name,
              address: v.address || undefined,
            },
          }),
    onSuccess: async () => {
      toast.success(existing ? 'Plant saved' : 'Plant added');
      await queryClient.invalidateQueries({ queryKey: ['plants'] });
      onClose();
    },
    onError: (e) => {
      setError(describeError(e));
    },
  });
  const { errors } = form.formState;
  return (
    <Dialog
      open
      size="form"
      title={existing ? `Edit ${existing.name}` : 'Add plant'}
      onClose={onClose}
      closeOnBackdrop={false}
      actions={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            busy={save.isPending}
            onClick={() => {
              void form.handleSubmit(
                (v) => {
                  setError(null);
                  save.mutate(v);
                },
                (e) => {
                  focusFirstInvalid(e, ['erp_plant_code', 'name', 'address'], form.setFocus);
                },
              )();
            }}
            data-testid="plant-save"
          >
            {save.isPending ? 'Saving' : 'Save plant'}
          </Button>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
        }}
      >
        <TextField
          label="Plant code"
          hint={existing ? 'The code cannot change.' : 'As in your ERP.'}
          readOnly={existing !== null}
          error={errors.erp_plant_code?.message}
          data-testid="plant-code"
          {...form.register('erp_plant_code')}
        />
        <TextField
          label="Name"
          error={errors.name?.message}
          data-testid="plant-name"
          {...form.register('name')}
        />
        <TextField
          label="Address"
          optional
          error={errors.address?.message}
          {...form.register('address')}
        />
        {error && (
          <Banner tone="danger" role="alert">
            {error}
          </Banner>
        )}
      </form>
    </Dialog>
  );
}

const storageSchema = z.object({
  erp_code: z.string().trim().min(1, 'Enter the location code.').max(20),
  name: z.string().trim().min(1, 'Enter a name.').max(200),
});
type StorageValues = z.infer<typeof storageSchema>;

function StorageDialog({ plant, onClose }: { plant: PlantOut; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const key = ['storage', plant.id];
  const list = useQuery({
    queryKey: key,
    queryFn: () => apiRequest<{ items: StorageOut[] }>(`/plants/${plant.id}/storage-locations`),
  });
  const form = useForm<StorageValues>({
    resolver: zodResolver(storageSchema),
    defaultValues: { erp_code: '', name: '' },
  });
  const add = useMutation({
    mutationFn: (v: StorageValues) =>
      apiRequest(`/plants/${plant.id}/storage-locations`, { method: 'POST', body: v }),
    onSuccess: async () => {
      form.reset();
      setError(null);
      toast.success('Storage location added');
      await queryClient.invalidateQueries({ queryKey: key });
    },
    onError: (e) => {
      setError(describeError(e));
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiRequest(`/storage-locations/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      toast.success('Storage location removed');
      await queryClient.invalidateQueries({ queryKey: key });
    },
    onError: (e) => {
      setError(describeError(e, 'Could not remove it. Try again.'));
    },
  });
  const { errors } = form.formState;
  return (
    <Dialog
      open
      size="form"
      title={`Storage locations in ${plant.name}`}
      onClose={onClose}
      actions={<Button onClick={onClose}>Done</Button>}
      data-testid="storage-dialog"
    >
      <div className="flex flex-col gap-4">
        {list.isPending ? (
          <p role="status">Loading</p>
        ) : list.isError ? (
          <Banner tone="danger" role="alert">
            Could not load storage locations.
          </Banner>
        ) : list.data.items.length === 0 ? (
          <p className="text-text-muted">No storage locations yet.</p>
        ) : (
          <ul className="divide-y divide-border rounded-card border border-border">
            {list.data.items.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-3 px-3 py-1">
                <span>
                  <span className="font-medium">{s.erp_code}</span> · {s.name}
                </span>
                <Button
                  variant="quiet"
                  onClick={() => {
                    remove.mutate(s.id);
                  }}
                  aria-label={`Remove ${s.name}`}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form
          noValidate
          className="flex flex-wrap items-start gap-3"
          onSubmit={(e) => {
            void form.handleSubmit((v) => {
              add.mutate(v);
            })(e);
          }}
        >
          <div className="min-w-32 flex-1">
            <TextField
              label="Location code"
              error={errors.erp_code?.message}
              data-testid="storage-code"
              {...form.register('erp_code')}
            />
          </div>
          <div className="min-w-48 flex-[2]">
            <TextField
              label="Name"
              error={errors.name?.message}
              data-testid="storage-name"
              {...form.register('name')}
            />
          </div>
          <Button
            type="submit"
            variant="secondary"
            className="mt-6"
            busy={add.isPending}
            data-testid="storage-add"
          >
            {add.isPending ? 'Adding' : 'Add location'}
          </Button>
        </form>
        {error && (
          <Banner tone="danger" role="alert">
            {error}
          </Banner>
        )}
      </div>
    </Dialog>
  );
}

export function PlantsPanel() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const plants = useAllPages<PlantOut>(['plants'], '/plants');
  const [editing, setEditing] = useState<PlantOut | 'new' | null>(null);
  const [locations, setLocations] = useState<PlantOut | null>(null);
  const [deleting, setDeleting] = useState<PlantOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const columns: Column<PlantOut>[] = [
    {
      id: 'code',
      header: 'Code',
      cell: (p) => p.erp_plant_code,
      sortValue: (p) => p.erp_plant_code,
      searchText: (p) => p.erp_plant_code,
    },
    {
      id: 'name',
      header: 'Name',
      cell: (p) => p.name,
      sortValue: (p) => p.name,
      searchText: (p) => p.name,
    },
    { id: 'address', header: 'Address', cell: (p) => p.address ?? 'Not set' },
    {
      id: 'actions',
      header: 'Actions',
      cell: (p) => (
        <span className="flex flex-wrap gap-1">
          <Button
            variant="quiet"
            onClick={() => {
              setLocations(p);
            }}
            data-testid={`locations-${p.erp_plant_code}`}
          >
            Storage locations
          </Button>
          <Button
            variant="quiet"
            onClick={() => {
              setEditing(p);
            }}
            aria-label={`Edit ${p.name}`}
          >
            Edit
          </Button>
          <Button
            variant="quiet"
            onClick={() => {
              setError(null);
              setDeleting(p);
            }}
            aria-label={`Delete ${p.name}`}
          >
            Delete
          </Button>
        </span>
      ),
    },
  ];
  const table = useClientTable({
    rows: plants.data ?? [],
    columns,
    initialSort: { id: 'code', dir: 'asc' },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiRequest(`/plants/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      setDeleting(null);
      toast.success('Plant deleted');
      await queryClient.invalidateQueries({ queryKey: ['plants'] });
    },
    onError: (e) => {
      setError(describeError(e, 'Could not delete the plant. Try again.'));
    },
  });

  return (
    <>
      <DataTable
        noun="plants"
        nounSingular="plant"
        testId="plants-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(p) => p.id}
        state={table.state}
        onStateChange={table.setState}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={plants.isFetching}
        error={plants.error}
        onRetry={() => void plants.refetch()}
        searchPlaceholder="Search by code or name"
        empty={{
          title: 'No plants yet',
          description: 'Add your plants so people can be given access to them.',
          action: (
            <Button
              onClick={() => {
                setEditing('new');
              }}
            >
              Add plant
            </Button>
          ),
        }}
        actions={
          <Button
            onClick={() => {
              setEditing('new');
            }}
            data-testid="add-plant"
          >
            Add plant
          </Button>
        }
      />
      {editing && (
        <PlantDialog
          plant={editing}
          onClose={() => {
            setEditing(null);
          }}
        />
      )}
      {locations && (
        <StorageDialog
          plant={locations}
          onClose={() => {
            setLocations(null);
          }}
        />
      )}
      <ConfirmDialog
        open={deleting !== null}
        title={`Delete ${deleting?.name ?? 'plant'}?`}
        confirmLabel="Delete plant"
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
        Records already linked to this plant keep their history.
      </ConfirmDialog>
    </>
  );
}
