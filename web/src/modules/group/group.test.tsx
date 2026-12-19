import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import {
  groupAdminUser,
  json,
  NOTICE,
  nth,
  page,
  platformAdminUser,
  renderApp,
  session,
} from '@/test/utils';

const company = (over: Record<string, unknown> = {}) => ({
  id: 'c1',
  name: 'Alpha Ltd',
  alias: 'ALPHA',
  group_id: 'g1',
  erp_type: 'SAP',
  paused: false,
  paused_at: null,
  pause_reason: null,
  created_at: '2026-01-01T00:00:00Z',
  ...over,
});
const sub = (over: Record<string, unknown> = {}) => ({
  id: 's1',
  company_id: 'c1',
  company_name: 'Alpha Ltd',
  group_id: 'g1',
  status: 'active',
  starts_on: '2026-01-01',
  ends_on: '2027-01-01',
  created_at: '2026-01-01T00:00:00Z',
  ...over,
});
const firstOf = async (id: string) => nth(await screen.findAllByTestId(id), 0);

describe('Companies (Group Admin)', () => {
  it('shows each company with its newest subscription and pause state', async () => {
    session(groupAdminUser, {
      'GET /companies': () =>
        page([
          company(),
          company({ id: 'c2', name: 'Beta', alias: 'BETA', paused: true, erp_type: null }),
        ]),
      'GET /subscriptions': () =>
        page([
          sub({ status: 'ended', created_at: '2025-01-01T00:00:00Z' }),
          sub({ id: 's2', created_at: '2026-06-01T00:00:00Z' }),
        ]),
    });
    renderApp('/group/companies');
    expect((await screen.findAllByText('Active until 1 Jan 2027'))[0]).toBeInTheDocument();
    expect(screen.getAllByText('Paused')[0]).toBeInTheDocument();
    expect(screen.getAllByText('None')[0]).toBeInTheDocument();
  });

  it('pauses a company only with a reason', async () => {
    const { calls } = session(groupAdminUser, {
      'GET /companies': () => page([company()]),
      'GET /subscriptions': () => page([sub()]),
      'POST /companies/c1/pause': () => json({}),
    });
    renderApp('/group/companies');
    await userEvent.click(await firstOf('company-actions-ALPHA'));
    await userEvent.click(await firstOf('pause-ALPHA'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    expect(await screen.findByText('Say why the company is being paused.')).toBeInTheDocument();
    await userEvent.type(screen.getByTestId('pause-reason'), 'Contract dispute');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.find((c) => c.path === '/companies/c1/pause')?.body).toEqual({
        reason: 'Contract dispute',
      });
    });
  });

  it('unpauses a paused company', async () => {
    const { calls } = session(groupAdminUser, {
      'GET /companies': () => page([company({ paused: true })]),
      'GET /subscriptions': () => page([sub()]),
      'POST /companies/c1/unpause': () => json({}),
    });
    renderApp('/group/companies');
    await userEvent.click(await firstOf('company-actions-ALPHA'));
    await userEvent.click(await firstOf('unpause-ALPHA'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/companies/c1/unpause')).toBe(true);
    });
  });

  it('requests a subscription for a company that has none, and shows a refusal', async () => {
    let n = 0;
    const { calls } = session(groupAdminUser, {
      'GET /companies': () => page([company()]),
      'GET /subscriptions': () => page([]),
      'POST /companies/c1/subscription-requests': () =>
        ++n === 1 ? json({ code: 'conflict', title: 'x' }, 409) : json({}, 201),
    });
    renderApp('/group/companies');
    await userEvent.click(await firstOf('company-actions-ALPHA'));
    await userEvent.click(await firstOf('request-ALPHA'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    expect(await screen.findByTestId('confirm-error')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.filter((c) => c.path.endsWith('/subscription-requests'))).toHaveLength(2);
    });
  });

  it('filters by access and subscription', async () => {
    session(groupAdminUser, {
      'GET /companies': () => page([company(), company({ id: 'c2', name: 'Beta', alias: 'BETA' })]),
      'GET /subscriptions': () => page([sub()]),
    });
    renderApp('/group/companies');
    await userEvent.selectOptions(await screen.findByLabelText('Subscription'), 'none');
    expect(await screen.findAllByText('Beta')).not.toHaveLength(0);
    expect(screen.queryByText('Alpha Ltd')).toBeNull();
  });
});

describe('Add company and add group', () => {
  const fill = async (alias = 'newco') => {
    await userEvent.type(await screen.findByTestId('org-name'), 'New Co');
    await userEvent.type(screen.getByTestId('org-alias'), alias);
    await userEvent.type(screen.getByTestId('admin-name'), 'Boss Person');
    await userEvent.type(screen.getByTestId('admin-email'), 'boss@newco.example');
  };

  it('asks for every field, then for the alias to be confirmed, then creates the company', async () => {
    const { calls } = session(groupAdminUser, {
      'GET /consent-notices': () => ({ items: [NOTICE] }),
      'GET /companies': () => page([]),
      'GET /subscriptions': () => page([]),
      'POST /companies': () => json(company(), 201),
    });
    renderApp('/group/companies/new');
    const submit = await screen.findByTestId('org-create');
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(submit);
    await waitFor(() => {
      expect(screen.getByTestId('org-name')).toHaveFocus();
    });
    await fill();
    await userEvent.type(screen.getByTestId('org-domains'), 'newco.example, other.example');
    expect(screen.getByTestId('org-alias')).toHaveValue('NEWCO');
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('org-create'));
    expect(await screen.findByText('Create New Co with alias NEWCO?')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/companies')).toBe(true);
    });
    expect(calls.find((c) => c.path === '/companies' && c.method === 'POST')?.body).toMatchObject({
      alias: 'NEWCO',
      allowed_domains: ['newco.example', 'other.example'],
      admin: { name: 'Boss Person', email: 'boss@newco.example' },
      consent: { notice_version: 3 },
    });
  });

  it('wants at least one allowed domain for a company', async () => {
    session(groupAdminUser, { 'GET /consent-notices': () => ({ items: [NOTICE] }) });
    renderApp('/group/companies/new');
    await fill();
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('org-create'));
    expect(await screen.findByText('Add at least one allowed email domain.')).toBeInTheDocument();
  });

  it('shows a taken alias beside the alias field', async () => {
    session(groupAdminUser, {
      'GET /consent-notices': () => ({ items: [NOTICE] }),
      'POST /companies': () => json({ code: 'conflict', title: 'x' }, 409),
    });
    renderApp('/group/companies/new');
    await fill();
    await userEvent.type(screen.getByTestId('org-domains'), 'newco.example');
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('org-create'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    expect(await screen.findByText('Alias NEWCO is already taken.')).toBeInTheDocument();
  });

  it('adds a group as Platform, with its first Group Admin', async () => {
    const { calls } = session(platformAdminUser, {
      'GET /consent-notices': () => ({ items: [NOTICE] }),
      'POST /groups': () => json({}, 201),
      'GET /groups': () => page([]),
      'GET /subscriptions': () => page([]),
    });
    renderApp('/platform/groups/new');
    await fill('grp1');
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('org-create'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/groups')).toBe(true);
    });
    expect(calls.find((c) => c.path === '/groups' && c.method === 'POST')?.body).not.toHaveProperty(
      'allowed_domains',
    );
  });

  it('blocks saving when no consent notice is published', async () => {
    session(groupAdminUser, { 'GET /consent-notices': () => ({ items: [] }) });
    renderApp('/group/companies/new');
    expect(await screen.findByTestId('consent-missing')).toBeInTheDocument();
    expect(screen.getByTestId('org-create')).toBeDisabled();
  });
});

describe('Group Admins', () => {
  it('lists and adds Group Admins without roles or plants', async () => {
    const { calls } = session(groupAdminUser, {
      'GET /consent-notices': () => ({ items: [NOTICE] }),
      'GET /group/users': () => page([]),
      'POST /group/users': () => json({ id: 'x', email: 'a@b.example' }, 201),
    });
    renderApp('/group/admins/new');
    await userEvent.type(await screen.findByTestId('user-name'), 'Second Admin');
    await userEvent.type(screen.getByTestId('user-email'), 'second@g.example');
    expect(screen.queryByTestId('role-checks')).toBeNull();
    await userEvent.click(await screen.findByTestId('consent-checkbox'));
    await userEvent.click(screen.getByTestId('user-save'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/group/users')).toBe(true);
    });
    expect(calls.some((c) => c.path === '/roles' || c.path === '/plants')).toBe(false);
  });
});
