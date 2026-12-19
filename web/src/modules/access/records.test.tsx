import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  adminUser,
  groupAdminUser,
  json,
  nth,
  page,
  platformAdminUser,
  renderApp,
  session,
} from '@/test/utils';

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const future = (days: number) =>
  new Date(Date.now() + days * 86_400_000 + 5.5 * 3_600_000).toISOString().slice(0, 16);

const grant = (over: Record<string, unknown> = {}) => ({
  id: 'g1',
  group_id: 'grp',
  company_id: 'c1',
  scope: 'company',
  mode: 'read_only',
  reason: 'Fix report',
  starts_at: '2026-12-01T00:00:00Z',
  ends_at: '2999-12-01T00:00:00Z',
  granted_by: 'u1',
  revoked_at: null,
  active: true,
  ...over,
});

describe('Support access', () => {
  it('lists grants and ends one after a confirmation', async () => {
    const { calls } = session(adminUser, {
      'GET /support-grants': () =>
        page([
          grant(),
          grant({
            id: 'g2',
            active: false,
            revoked_at: '2026-12-02T00:00:00Z',
            mode: 'read_write',
          }),
        ]),
      'POST /support-grants/g1/revoke': () => json({}),
    });
    renderApp('/access/support');
    await userEvent.click(nth(await screen.findAllByTestId('end-grant-g1'), 0));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/support-grants/g1/revoke')).toBe(true);
    });
  });

  it('checks the end time and reason, warns about edit access, then gives access', async () => {
    const { calls } = session(adminUser, {
      'GET /support-grants': () => page([]),
      'POST /support-grants': () => json(grant(), 201),
    });
    renderApp('/access/support');
    await userEvent.click(await screen.findByTestId('give-access'));
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByText('Choose when access ends.')).toBeInTheDocument();
    expect(screen.getByText('Say why access is needed.')).toBeInTheDocument();
    await userEvent.type(screen.getByTestId('grant-ends'), '2020-01-01T10:00');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByText('Choose a time in the future.')).toBeInTheDocument();
    await userEvent.clear(screen.getByTestId('grant-ends'));
    await userEvent.type(screen.getByTestId('grant-ends'), future(90));
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByText(/at most 30 days/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByTestId('grant-mode'), 'read_write');
    expect(screen.getByTestId('grant-write-warning')).toBeInTheDocument();
    await userEvent.clear(screen.getByTestId('grant-ends'));
    await userEvent.type(screen.getByTestId('grant-ends'), future(3));
    await userEvent.type(screen.getByTestId('grant-reason'), 'Help with import');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/support-grants')).toBe(true);
    });
    expect(
      calls.find((c) => c.method === 'POST' && c.path === '/support-grants')?.body,
    ).toMatchObject({
      scope: 'company',
      company_id: 'c1',
      mode: 'read_write',
      reason: 'Help with import',
    });
  });

  it('lets a Group Admin choose the whole group or one company', async () => {
    const { calls } = session(groupAdminUser, {
      'GET /group/companies': () => page([{ id: 'c9', name: 'Nine', alias: 'NINE' }]),
      'GET /support-grants': () => page([]),
      'POST /support-grants': () => json(grant(), 201),
    });
    renderApp('/group/support');
    await userEvent.click(await screen.findByTestId('give-access'));
    await within(await screen.findByTestId('grant-dialog')).findByRole('option', { name: 'Nine' });
    await userEvent.selectOptions(screen.getByTestId('grant-scope'), 'c9');
    await userEvent.type(screen.getByTestId('grant-ends'), future(2));
    await userEvent.type(screen.getByTestId('grant-reason'), 'Why');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(
        calls.find((c) => c.method === 'POST' && c.path === '/support-grants')?.body,
      ).toMatchObject({
        scope: 'company',
        company_id: 'c9',
      });
    });
  });
});

describe('Audit log', () => {
  const entry = (id: string) => ({
    id,
    at: '2026-12-02T05:00:00Z',
    actor_id: 'aaaaaaaa-1111',
    actor_tier: 'company',
    action: 'users.create',
    entity_type: 'users',
    entity_id: 'bbbbbbbb-2222',
    before: null,
    after: { name: 'X' },
    company_id: 'c1',
    group_id: 'g1',
    support_session: id === 'e2',
  });

  it('filters, pages and opens an entry with before and after', async () => {
    const { calls } = session(adminUser, {
      'GET /audit-log': (c) =>
        c.query.get('cursor') ? page([entry('e3')]) : page([entry('e1'), entry('e2')], 'next1'),
    });
    renderApp('/access/audit');
    await userEvent.click(nth(await screen.findAllByTestId('audit-row-e1'), 0));
    const detail = await screen.findByTestId('audit-detail');
    expect(within(detail).getByText(/"name": "X"/)).toBeInTheDocument();
    await userEvent.click(within(detail).getByRole('button', { name: 'Close' }));
    await userEvent.type(screen.getByTestId('audit-action'), 'users.create');
    await userEvent.type(screen.getByTestId('audit-since'), '2026-12-01');
    await userEvent.click(screen.getByTestId('audit-apply'));
    await waitFor(() => {
      expect(
        calls.some((c) => c.query.get('action') === 'users.create' && c.query.has('since')),
      ).toBe(true);
    });
    await userEvent.click(screen.getByTestId('audit-table-next'));
    await waitFor(() => {
      expect(calls.some((c) => c.query.get('cursor') === 'next1')).toBe(true);
    });
  });

  it('refuses a malformed action or record type before asking the server', async () => {
    const { calls } = session(adminUser, { 'GET /audit-log': () => page([]) });
    renderApp('/access/audit');
    await userEvent.type(await screen.findByTestId('audit-action'), 'Bad Action!');
    await userEvent.click(screen.getByTestId('audit-apply'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/lower-case letters, dots/);
    await userEvent.clear(screen.getByTestId('audit-action'));
    await userEvent.type(screen.getByTestId('audit-entity'), 'Bad-Type');
    await userEvent.click(screen.getByTestId('audit-export'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Record type/);
    expect(calls.some((c) => c.path === '/audit-log/export')).toBe(false);
  });

  it('exports the filtered log to Excel', async () => {
    const created = vi.fn(() => 'blob:x');
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);
    const { calls } = session(adminUser, {
      'GET /audit-log': () => page([]),
      'GET /audit-log/export': () =>
        new Response('x', {
          status: 200,
          headers: {
            'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'content-disposition': 'attachment; filename="audit.xlsx"',
          },
        }),
    });
    renderApp('/access/audit');
    await userEvent.type(await screen.findByTestId('audit-entity'), 'users');
    await userEvent.click(screen.getByTestId('audit-export'));
    expect(await screen.findByText('Excel file downloaded')).toBeInTheDocument();
    expect(click).toHaveBeenCalled();
    expect(calls.find((c) => c.path === '/audit-log/export')?.query.get('entity_type')).toBe(
      'users',
    );
  });

  it('says so when the export fails', async () => {
    session(adminUser, {
      'GET /audit-log': () => page([]),
      'GET /audit-log/export': () => json({ title: 'x' }, 403),
    });
    renderApp('/access/audit');
    await userEvent.click(await screen.findByTestId('audit-export'));
    expect(await screen.findByText(/do not have access/)).toBeInTheDocument();
  });

  it('works the same for Platform', async () => {
    session(platformAdminUser, { 'GET /audit-log': () => page([]) });
    renderApp('/platform/audit-log');
    expect(await screen.findByText('Platform actions show here.')).toBeInTheDocument();
  });
});

describe('Privacy and consent (admin)', () => {
  const people = [
    {
      id: 'p1',
      name: 'Ravi',
      email: 'r@a.example',
      status: 'active',
      tier: 'company',
      is_admin: false,
      phone: null,
      roles: [],
      plant_ids: [],
      first_signin_at: null,
      created_at: 'x',
      deleted_at: null,
    },
  ];
  it("shows a person's consents and withdraws one on their behalf", async () => {
    const { calls } = session(adminUser, {
      'GET /users': () => page(people),
      'GET /users/p1/consent': () => ({
        items: [
          {
            id: 'k1',
            purpose: 'run_insurance_claims',
            notice_version: 2,
            given_at: '2026-01-01T00:00:00Z',
            given_by: 'u',
            withdrawn_at: null,
            withdrawn_by: null,
            withdrawal_reason: null,
          },
          {
            id: 'k0',
            purpose: 'old',
            notice_version: 1,
            given_at: '2025-01-01T00:00:00Z',
            given_by: 'u',
            withdrawn_at: '2025-06-01T00:00:00Z',
            withdrawn_by: 'u',
            withdrawal_reason: null,
          },
        ],
      }),
      'POST /users/p1/withdraw-consent': () => json({}),
    });
    renderApp('/access/privacy');
    await userEvent.click(nth(await screen.findAllByTestId('consents-p1'), 0));
    expect(await screen.findByText(/Withdrawn 1 Jun 2025/)).toBeInTheDocument();
    await userEvent.click(await screen.findByTestId('withdraw-consent-k1'));
    const dialog = nth(await screen.findAllByRole('dialog'), 0);
    await userEvent.type(within(dialog).getByRole('textbox', { name: /WITHDRAW/ }), 'WITHDRAW');
    await userEvent.click(within(dialog).getByRole('button', { name: /Withdraw consent/ }));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/users/p1/withdraw-consent')).toBe(true);
    });
  });
});
