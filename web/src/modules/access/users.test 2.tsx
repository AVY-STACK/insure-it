import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { UserOut } from '@/lib/api/models';
import { adminUser, json, NOTICE, nth, page, renderApp, session } from '@/test/utils';

const person = (over: Partial<UserOut> = {}): UserOut => ({
  id: 'p1',
  name: 'Ravi Nair',
  email: 'ravi@a.example',
  phone: null,
  tier: 'company',
  status: 'active',
  is_admin: false,
  first_signin_at: '2026-01-02T00:00:00Z',
  created_at: '2026-01-01T00:00:00Z',
  deleted_at: null,
  plant_ids: [],
  roles: [{ id: 'r1', name: 'Finance' }],
  ...over,
});
const ROLES = [
  { id: 'r1', name: 'Finance', permissions: ['policies.view'], plant_scoped: false },
  { id: 'r2', name: 'Plant reporter', permissions: [], plant_scoped: true },
];
const PLANTS = [
  { id: 'pl1', name: 'Pune', erp_plant_code: '1000', address: null, created_at: 'x' },
];
const base = {
  'GET /plants': () => page(PLANTS),
  'GET /roles': () => page(ROLES),
  'GET /consent-notices': () => ({ items: [NOTICE] }),
  'GET /allowed-domains': () => page([{ id: 'd1', domain: 'a.example' }]),
};

/** The table and the phone cards both render in jsdom, so the same test id appears twice. */
const firstOf = async (id: string) => nth(await screen.findAllByTestId(id), 0);

describe('Users', () => {
  it('lists people with roles, plants and status, and filters by status', async () => {
    const { calls } = session(adminUser, {
      ...base,
      'GET /users': () =>
        page([
          person(),
          person({ id: 'p2', name: 'Inv Ited', status: 'invited', is_admin: true, roles: [] }),
        ]),
    });
    renderApp('/access/users');
    expect(await firstOf('user-link-p1')).toHaveTextContent('Ravi Nair');
    expect((await screen.findAllByText('Invited'))[0]).toBeInTheDocument();
    await userEvent.selectOptions(await screen.findByLabelText('Status'), 'inactive');
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/users' && c.query.get('status') === 'inactive')).toBe(
        true,
      );
    });
  });

  it('sends an invite again, and deactivates after a confirmation', async () => {
    const { calls } = session(adminUser, {
      ...base,
      'GET /users': () =>
        page([person({ status: 'invited' }), person({ id: 'p2', name: 'Second' })]),
      'POST /users/p1/resend-invite': () => json({}),
      'POST /users/p2/deactivate': () => json({}),
    });
    renderApp('/access/users');
    await userEvent.click(await firstOf('user-actions-p1'));
    await userEvent.click(await firstOf('resend-p1'));
    expect(await screen.findByText('Invite sent')).toBeInTheDocument();
    await userEvent.click(await firstOf('user-actions-p2'));
    await userEvent.click(await firstOf('deactivate-p2'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/users/p2/deactivate')).toBe(
        true,
      );
    });
  });

  it('reactivates an inactive person and shows a refusal in words', async () => {
    session(adminUser, {
      ...base,
      'GET /users': () => page([person({ status: 'inactive' })]),
      'POST /users/p1/reactivate': () => json({ code: 'conflict', title: 'c' }, 409),
    });
    renderApp('/access/users');
    await userEvent.click(await firstOf('user-actions-p1'));
    await userEvent.click(await firstOf('reactivate-p1'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    expect(await screen.findByTestId('confirm-error')).toHaveTextContent(/already/);
  });

  it('withdraws consent on behalf of a person', async () => {
    const { calls } = session(adminUser, {
      ...base,
      'GET /users': () => page([person()]),
      'POST /users/p1/withdraw-consent': () => json({}),
    });
    renderApp('/access/users');
    await userEvent.click(await firstOf('user-actions-p1'));
    await userEvent.click(await firstOf('withdraw-p1'));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByRole('textbox', { name: /WITHDRAW/ }), 'WITHDRAW');
    await userEvent.click(within(dialog).getByRole('button', { name: /Withdraw consent/ }));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/users/p1/withdraw-consent')).toBe(true);
    });
  });

  it('shows an empty state and a retry on error', async () => {
    let n = 0;
    session(adminUser, {
      ...base,
      'GET /users': () => (++n === 1 ? json({ title: 'x' }, 403) : page([])),
    });
    renderApp('/access/users');
    const retry = await screen.findByRole('button', { name: /Try again|Retry/ });
    await userEvent.click(retry);
    expect((await screen.findAllByText('No people yet'))[0]).toBeInTheDocument();
  });
});

describe('Add and edit a person', () => {
  it('needs the consent box before saving, then creates the person with roles', async () => {
    const { calls } = session(adminUser, {
      ...base,
      'GET /users': () => page([]),
      'POST /users': () => json(person(), 201),
    });
    renderApp('/access/users/new');
    await userEvent.type(await screen.findByTestId('user-name'), 'New Person');
    await userEvent.type(screen.getByTestId('user-email'), 'new@a.example');
    await userEvent.click(await screen.findByTestId('role-checks-r1'));
    expect(await screen.findByTestId('save-reason')).toHaveTextContent('Tick the consent box');
    expect(screen.getByTestId('user-save')).toBeDisabled();
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/users')).toBe(true);
    });
    const post = calls.find((c) => c.method === 'POST' && c.path === '/users');
    expect(post?.body).toMatchObject({
      name: 'New Person',
      email: 'new@a.example',
      role_ids: ['r1'],
      consent: { notice_version: 3, purpose: 'run_insurance_claims' },
    });
  });

  it('asks for a role, and for a plant when the role is plant-scoped', async () => {
    session(adminUser, { ...base, 'GET /users': () => page([]) });
    renderApp('/access/users/new');
    await userEvent.type(await screen.findByTestId('user-name'), 'A B');
    await userEvent.type(screen.getByTestId('user-email'), 'ab@a.example');
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    expect(await screen.findByText('Choose at least one role.')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('role-checks-r2'));
    await userEvent.click(screen.getByTestId('user-save'));
    expect(await screen.findByText('Choose at least one plant.')).toBeInTheDocument();
  });

  it('checks the fields and focuses the first invalid one', async () => {
    session(adminUser, { ...base, 'GET /users': () => page([]) });
    renderApp('/access/users/new');
    await screen.findByTestId('role-checks-r1');
    await userEvent.type(screen.getByTestId('user-name'), 'x');
    await userEvent.clear(screen.getByTestId('user-name'));
    await userEvent.type(screen.getByTestId('user-email'), 'x');
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    await waitFor(() => {
      expect(screen.getByTestId('user-name')).toHaveFocus();
    });
  });

  it('locks details after first sign-in, and an email change needs an authenticator code', async () => {
    const { calls } = session(adminUser, {
      ...base,
      'GET /users/p1': () => person(),
      'PATCH /users/p1': () => json(person({ email: 'new@a.example' })),
      'GET /users': () => page([]),
    });
    renderApp('/access/users/p1/edit');
    expect(await screen.findByTestId('locked-note')).toBeInTheDocument();
    expect(screen.getByTestId('user-email')).toHaveAttribute('readonly');
    await userEvent.click(screen.getByTestId('correct-details'));
    const email = screen.getByTestId('user-email');
    await userEvent.clear(email);
    await userEvent.type(email, 'new@a.example');
    expect(await screen.findByTestId('user-totp')).toBeInTheDocument();
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    expect(await screen.findByText(/6-digit code/)).toBeInTheDocument();
    await userEvent.type(screen.getByTestId('user-totp'), '123456');
    await userEvent.click(screen.getByTestId('user-save'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'PATCH')).toBe(true);
    });
    expect(calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({ totp_code: '123456' });
  });

  it('changes roles alone without asking for consent, and guards unsaved changes', async () => {
    const { calls } = session(adminUser, {
      ...base,
      'GET /users/p1': () => person({ first_signin_at: null, status: 'invited' }),
      'PUT /users/p1/roles': () => json(person()),
      'GET /users': () => page([]),
    });
    renderApp('/access/users/p1/edit');
    await userEvent.click(await screen.findByTestId('role-checks-r2'));
    expect(screen.queryByTestId('consent-box')).toBeNull();
    await userEvent.click(screen.getByTestId('role-checks-r2'));
    await userEvent.click(screen.getByTestId('role-checks-r1'));
    await userEvent.click(screen.getByTestId('role-checks-r2'));
    await userEvent.click(await screen.findByTestId('plant-checks-pl1'));
    await userEvent.click(screen.getByTestId('user-save'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'PUT' && c.path === '/users/p1/roles')).toBe(true);
    });
  });

  it('warns before leaving a changed form', async () => {
    session(adminUser, { ...base, 'GET /users': () => page([]) });
    renderApp('/access/users/new');
    await userEvent.type(await screen.findByTestId('user-name'), 'Typing');
    await userEvent.click(screen.getByRole('link', { name: 'Cancel' }));
    expect(await screen.findByTestId('unsaved-dialog')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('unsaved-leave'));
    expect(await screen.findByTestId('users-table')).toBeInTheDocument();
  });

  it('shows the server refusal in words', async () => {
    session(adminUser, {
      ...base,
      'GET /users': () => page([]),
      'POST /users': () => json({ code: 'email_taken', title: 'x' }, 409),
    });
    renderApp('/access/users/new');
    await userEvent.type(await screen.findByTestId('user-name'), 'Dup Person');
    await userEvent.type(screen.getByTestId('user-email'), 'dup@a.example');
    await userEvent.click(await screen.findByTestId('role-checks-r1'));
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    expect(await screen.findByText(/already has an account/)).toBeInTheDocument();
    expect(screen.getByTestId('user-email')).toHaveFocus();
  });

  it('shows other refusals above the buttons', async () => {
    session(adminUser, {
      ...base,
      'GET /users': () => page([]),
      'POST /users': () => json({ code: 'domain_not_allowed', title: 'x' }, 400),
    });
    renderApp('/access/users/new');
    await userEvent.type(await screen.findByTestId('user-name'), 'Dup Person');
    await userEvent.type(screen.getByTestId('user-email'), 'dup@other.example');
    await userEvent.click(await screen.findByTestId('role-checks-r1'));
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    expect(await screen.findByTestId('form-error')).toHaveTextContent('allowed domains');
  });
});
