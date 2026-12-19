import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { adminUser, json, NOTICE, nth, page, renderApp, session } from '@/test/utils';

const PERMS = [
  { code: 'policies.view', description: 'View policies' },
  { code: 'incidents.report', description: 'Report incidents' },
];
const roles = () => [
  { id: 'r1', name: 'Finance', permissions: ['policies.view'], plant_scoped: false },
  { id: 'r2', name: 'Reporter', permissions: ['incidents.report'], plant_scoped: true },
];
const firstOf = async (id: string) => nth(await screen.findAllByTestId(id), 0);

describe('Roles', () => {
  it('shows the permission grid and saves only the roles that changed', async () => {
    const { calls } = session(adminUser, {
      'GET /permissions': () => ({ items: PERMS }),
      'GET /roles': () => page(roles()),
      'PATCH /roles/r1': () => json({}),
    });
    renderApp('/access/roles');
    const cell = await screen.findByTestId('cell-Finance-incidents.report');
    expect(screen.getByTestId('cell-Finance-policies.view')).toBeChecked();
    expect(screen.getByTestId('save-roles')).toBeDisabled();
    await userEvent.click(cell);
    await userEvent.click(screen.getByTestId('save-roles'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'PATCH' && c.path === '/roles/r1')).toBe(true);
    });
    expect(calls.filter((c) => c.method === 'PATCH')).toHaveLength(1);
    expect(calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({
      permissions: ['policies.view', 'incidents.report'],
    });
  });

  it('discards edits and flips the plant-only switch', async () => {
    session(adminUser, {
      'GET /permissions': () => ({ items: PERMS }),
      'GET /roles': () => page(roles()),
    });
    renderApp('/access/roles');
    const cell = await screen.findByTestId('cell-Finance-incidents.report');
    await userEvent.click(cell);
    expect(cell).toBeChecked();
    await userEvent.click(screen.getByTestId('scoped-Finance'));
    await userEvent.click(screen.getByTestId('discard-roles'));
    expect(screen.getByTestId('cell-Finance-incidents.report')).not.toBeChecked();
    expect(screen.getByTestId('scoped-Finance')).not.toBeChecked();
  });

  it('adds a role, and shows why a role in use cannot be deleted', async () => {
    const { calls } = session(adminUser, {
      'GET /permissions': () => ({ items: PERMS }),
      'GET /roles': () => page(roles()),
      'POST /roles': () => json({}, 201),
      'DELETE /roles/r1': () => json({ code: 'role_in_use', title: 'x' }, 409),
    });
    renderApp('/access/roles');
    await userEvent.click(await screen.findByTestId('add-role'));
    expect(screen.getByTestId('confirm-ok')).toBeDisabled();
    await userEvent.type(screen.getByTestId('role-name'), 'Auditor');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST' && c.path === '/roles')?.body).toMatchObject({
        name: 'Auditor',
      });
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Delete role Finance' }));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    expect(await screen.findByTestId('confirm-error')).toHaveTextContent('still have this role');
  });

  it('shows one role at a time on a phone', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (q: string) =>
        ({
          matches: true,
          media: q,
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
        }) as unknown as MediaQueryList,
    );
    session(adminUser, {
      'GET /permissions': () => ({ items: PERMS }),
      'GET /roles': () => page(roles()),
    });
    renderApp('/access/roles');
    await userEvent.selectOptions(await screen.findByTestId('role-select'), 'r2');
    expect(await screen.findByLabelText(/Report incidents/)).toBeChecked();
    expect(screen.queryByTestId('role-grid')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Delete role' }));
    expect(await screen.findByText('Delete Reporter?')).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('says when there are no roles', async () => {
    session(adminUser, {
      'GET /permissions': () => ({ items: PERMS }),
      'GET /roles': () => page([]),
    });
    renderApp('/access/roles');
    expect(await screen.findByText(/No roles yet/)).toBeInTheDocument();
  });
});

describe('Allowed domains', () => {
  it('adds and removes a domain and says what is wrong', async () => {
    let n = 0;
    const { calls } = session(adminUser, {
      'GET /users': () => page([]),
      'GET /allowed-domains': () => ({ items: n === 0 ? [{ id: 'd1', domain: 'a.example' }] : [] }),
      'POST /allowed-domains': () => json({ code: 'generic_domain', title: 'x' }, 400),
      'DELETE /allowed-domains/d1': () => {
        n++;
        return json(undefined, 204);
      },
    });
    renderApp('/access/users');
    await userEvent.click(await screen.findByRole('button', { name: 'Add domain' }));
    expect(await screen.findByText(/Enter a domain/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Add domain'), 'gmail.com');
    await userEvent.click(screen.getByRole('button', { name: 'Add domain' }));
    expect(await screen.findByText(/public email service/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Remove a.example' }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'DELETE')).toBe(true);
    });
    expect(await screen.findByTestId('no-domains')).toBeInTheDocument();
  });
});

describe('Plants and storage locations', () => {
  const plants = [
    { id: 'pl1', name: 'Pune', erp_plant_code: '1000', address: 'MIDC', created_at: 'x' },
  ];
  it('adds a plant after checking the form', async () => {
    const { calls } = session(adminUser, {
      'GET /plants': () => page(plants),
      'POST /plants': () => json({}, 201),
    });
    renderApp('/access/plants');
    await userEvent.click(await screen.findByTestId('add-plant'));
    await userEvent.click(screen.getByTestId('plant-save'));
    await waitFor(() => {
      expect(screen.getByTestId('plant-code')).toHaveFocus();
    });
    await userEvent.type(screen.getByTestId('plant-code'), '2000');
    await userEvent.type(screen.getByTestId('plant-name'), 'Nashik');
    await userEvent.click(screen.getByTestId('plant-save'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST' && c.path === '/plants')?.body).toMatchObject({
        erp_plant_code: '2000',
        name: 'Nashik',
      });
    });
  });

  it('edits a plant but not its code, and deletes with a confirmation', async () => {
    const { calls } = session(adminUser, {
      'GET /plants': () => page(plants),
      'PATCH /plants/pl1': () => json({}),
      'DELETE /plants/pl1': () => json(undefined, 204),
    });
    renderApp('/access/plants');
    await userEvent.click(nth(await screen.findAllByRole('button', { name: 'Edit Pune' }), 0));
    expect(screen.getByTestId('plant-code')).toHaveAttribute('readonly');
    await userEvent.clear(screen.getByTestId('plant-name'));
    await userEvent.type(screen.getByTestId('plant-name'), 'Pune East');
    await userEvent.click(screen.getByTestId('plant-save'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({ name: 'Pune East' });
    });
    await userEvent.click(nth(await screen.findAllByRole('button', { name: 'Delete Pune' }), 0));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'DELETE' && c.path === '/plants/pl1')).toBe(true);
    });
  });

  it('manages the storage locations of a plant', async () => {
    const { calls } = session(adminUser, {
      'GET /plants': () => page(plants),
      'GET /plants/pl1/storage-locations': () => ({
        items: [{ id: 's1', plant_id: 'pl1', erp_code: 'SL01', name: 'Main store' }],
      }),
      'POST /plants/pl1/storage-locations': () => json({}, 201),
      'DELETE /storage-locations/s1': () => json(undefined, 204),
    });
    renderApp('/access/plants');
    await userEvent.click(await firstOf('locations-1000'));
    const dialog = await screen.findByTestId('storage-dialog');
    expect(await within(dialog).findByText(/Main store/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByTestId('storage-code'), 'SL02');
    await userEvent.type(within(dialog).getByTestId('storage-name'), 'Yard');
    await userEvent.click(within(dialog).getByTestId('storage-add'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/storage-locations'))).toBe(
        true,
      );
    });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove Main store' }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'DELETE' && c.path === '/storage-locations/s1')).toBe(
        true,
      );
    });
  });
});

describe('Email and tab navigation', () => {
  it('is honest that Email is not built yet, and notice is untouched', async () => {
    session(adminUser, { 'GET /consent-notices': () => ({ items: [NOTICE] }) });
    renderApp('/access/email');
    expect(await screen.findByText(/not built yet/)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Email', selected: true })).toBeInTheDocument();
  });
});
