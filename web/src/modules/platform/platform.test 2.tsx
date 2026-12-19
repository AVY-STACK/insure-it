import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { json, nth, page, platformAdminUser, renderApp, session } from '@/test/utils';
import { noticeStatus, PLACEHOLDER_TEXT } from './ConsentNoticesPage';

const notice = (over: Record<string, unknown> = {}) => ({
  id: 'n1',
  purpose: 'run_insurance_claims',
  version: 1,
  text: 'Real text',
  published: true,
  effective_from: '2026-01-01',
  ...over,
});
const sub = (over: Record<string, unknown> = {}) => ({
  id: 's1',
  company_id: 'c1',
  company_name: 'Alpha Ltd',
  group_id: 'g1',
  status: 'requested',
  starts_on: null,
  ends_on: null,
  created_at: '2026-01-01T00:00:00Z',
  ...over,
});
const group = { id: 'g1', name: 'Group One', alias: 'GRP1', status: 'active', created_at: 'x' };
const as = platformAdminUser;

describe('noticeStatus', () => {
  it('is Draft, Current or Earlier', () => {
    const all = [
      notice(),
      notice({ id: 'n2', version: 2 }),
      notice({ id: 'n3', version: 3, published: false }),
    ] as never[];
    expect(noticeStatus(nth(all, 0), all)).toBe('Earlier');
    expect(noticeStatus(nth(all, 1), all)).toBe('Current');
    expect(noticeStatus(nth(all, 2), all)).toBe('Draft');
  });
});

describe('Platform overview', () => {
  const overview = (over: Record<string, unknown> = {}) => ({
    groups_active: 3,
    groups_inactive: 0,
    companies: 7,
    subscriptions_requested: 2,
    active_support_grants: 1,
    retention_rules_unset: 2,
    notice_published: false,
    subscriptions_ending_30_days: [sub({ status: 'active', ends_on: '2027-01-01' })],
    ...over,
  });
  it('puts warnings first, then counts and renewals', async () => {
    session(as, { 'GET /platform/overview': () => overview() });
    renderApp('/platform');
    expect(await screen.findByText(/not set for 2 record types/)).toBeInTheDocument();
    expect(screen.getByText(/No consent notice is published/)).toBeInTheDocument();
    expect(screen.getByText('Alpha Ltd')).toBeInTheDocument();
    expect(screen.getByText('Companies').nextSibling).toHaveTextContent('7');
  });
  it('has no warnings when everything is set, and an empty renewals list', async () => {
    session(as, {
      'GET /platform/overview': () =>
        overview({
          retention_rules_unset: 0,
          notice_published: true,
          subscriptions_ending_30_days: [],
        }),
    });
    renderApp('/platform');
    expect(await screen.findByText(/No subscriptions ending/)).toBeInTheDocument();
    expect(screen.queryByText(/not set for/)).toBeNull();
  });
  it('offers a retry when it cannot load', async () => {
    let n = 0;
    session(as, {
      'GET /platform/overview': () => (++n === 1 ? json({ title: 'x' }, 403) : overview()),
    });
    renderApp('/platform');
    await userEvent.click(await screen.findByRole('button', { name: /Try again|Retry/ }));
    expect(await screen.findByText('Platform overview')).toBeInTheDocument();
  });
});

describe('Groups and subscriptions', () => {
  it('lists groups and activates a requested subscription with a start date', async () => {
    const { calls } = session(as, {
      'GET /groups': () => page([group]),
      'GET /subscriptions': () =>
        page([
          sub(),
          sub({
            id: 's2',
            company_name: 'Beta',
            status: 'active',
            starts_on: '2026-01-01',
            ends_on: '2026-12-25',
          }),
        ]),
      'POST /subscriptions/s1/activate': () => json({}),
      'POST /subscriptions/s2/end': () => json({}),
    });
    renderApp('/platform/groups');
    expect((await screen.findAllByText('Group One'))[0]).toBeInTheDocument();
    await userEvent.click(nth(await screen.findAllByTestId('activate-Alpha Ltd'), 0));
    await userEvent.clear(screen.getByTestId('sub-starts'));
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByText('Choose the start date.')).toBeInTheDocument();
    await userEvent.type(screen.getByTestId('sub-starts'), '2026-12-19');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.find((c) => c.path === '/subscriptions/s1/activate')?.body).toMatchObject({
        starts_on: '2026-12-19',
      });
    });
    await userEvent.click(
      nth(await screen.findAllByRole('button', { name: 'End subscription of Beta' }), 0),
    );
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/subscriptions/s2/end')).toBe(true);
    });
  });

  it('filters subscriptions by status and by ending soon', async () => {
    session(as, {
      'GET /groups': () => page([]),
      'GET /subscriptions': () =>
        page([
          sub(),
          sub({
            id: 's2',
            company_name: 'Beta',
            status: 'active',
            starts_on: '2026-01-01',
            ends_on: '2026-12-25',
          }),
        ]),
    });
    renderApp('/platform/groups');
    await userEvent.selectOptions(await screen.findByLabelText('Ending'), 'soon');
    expect(await screen.findAllByText('Beta')).not.toHaveLength(0);
    expect(screen.queryByText('Alpha Ltd')).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'requested');
    expect(await screen.findAllByText(/No results match/)).not.toHaveLength(0);
  });

  it('says when there are no groups', async () => {
    session(as, { 'GET /groups': () => page([]), 'GET /subscriptions': () => page([]) });
    renderApp('/platform/groups');
    expect((await screen.findAllByText(/No groups yet/))[0]).toBeInTheDocument();
  });
});

describe('Support grants (platform view)', () => {
  it('lists grants with the group name', async () => {
    session(as, {
      'GET /groups': () => page([group]),
      'GET /platform/support-grants': () =>
        page([
          {
            id: 'g1',
            group_id: 'g1',
            company_id: null,
            scope: 'group',
            mode: 'read_write',
            reason: 'Import help',
            starts_at: '2026-12-01T00:00:00Z',
            ends_at: '2999-01-01T00:00:00Z',
            granted_by: 'u',
            revoked_at: null,
            active: true,
          },
        ]),
    });
    renderApp('/platform/support-grants');
    expect((await screen.findAllByText('Group One'))[0]).toBeInTheDocument();
    expect(screen.getAllByText('Read and edit')[0]).toBeInTheDocument();
    expect(screen.getAllByText('Whole group')[0]).toBeInTheDocument();
  });
  it('explains an empty list', async () => {
    session(as, { 'GET /groups': () => page([]), 'GET /platform/support-grants': () => page([]) });
    renderApp('/platform/support-grants');
    expect((await screen.findAllByText(/No active support grants/i))[0]).toBeInTheDocument();
  });
});

describe('Consent notices', () => {
  it('shows status, edits a draft and creates a new version', async () => {
    const { calls } = session(as, {
      'GET /consent-notices': () => ({
        items: [notice(), notice({ id: 'n2', version: 2, published: false, effective_from: null })],
      }),
      'PATCH /consent-notices/n2': () => json({}),
      'POST /consent-notices': () => json({}, 201),
    });
    renderApp('/platform/consent-notices');
    expect((await screen.findAllByText('Current'))[0]).toBeInTheDocument();
    await userEvent.click(nth(await screen.findAllByTestId('edit-notice-2'), 0));
    await userEvent.clear(screen.getByTestId('notice-text'));
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByText('Enter the notice text.')).toBeInTheDocument();
    await userEvent.type(screen.getByTestId('notice-text'), 'New words');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ text: 'New words' });
    });
    await userEvent.click(await screen.findByTestId('new-notice'));
    await userEvent.type(screen.getByTestId('notice-text'), 'Draft words');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(
        calls.find((c) => c.method === 'POST' && c.path === '/consent-notices')?.body,
      ).toMatchObject({
        purpose: 'run_insurance_claims',
        text: 'Draft words',
      });
    });
  });

  it('will not publish placeholder text, but publishes real text', async () => {
    const { calls } = session(as, {
      'GET /consent-notices': () => ({
        items: [
          notice({ id: 'n2', version: 2, published: false, text: PLACEHOLDER_TEXT }),
          notice({ id: 'n3', version: 3, published: false, text: 'Reviewed text' }),
        ],
      }),
      'POST /consent-notices/n3/publish': () => json({}),
    });
    renderApp('/platform/consent-notices');
    await userEvent.click(nth(await screen.findAllByTestId('publish-notice-2'), 0));
    expect(await screen.findByTestId('placeholder-warning')).toBeInTheDocument();
    expect(screen.getByTestId('confirm-ok')).toBeDisabled();
    await userEvent.click(screen.getByTestId('confirm-cancel'));
    await userEvent.click(nth(await screen.findAllByTestId('publish-notice-3'), 0));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/consent-notices/n3/publish')).toBe(true);
    });
  });

  it('shows a refusal in words', async () => {
    session(as, {
      'GET /consent-notices': () => ({ items: [] }),
      'POST /consent-notices': () => json({ code: 'draft_exists', title: 'x' }, 409),
    });
    renderApp('/platform/consent-notices');
    await userEvent.click(await screen.findByTestId('new-notice'));
    await userEvent.type(screen.getByTestId('notice-text'), 'Words');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByTestId('confirm-error')).toHaveTextContent(/already a draft/);
  });
});

describe('Retention rules', () => {
  const rules = {
    unset_count: 1,
    items: [
      { record_type: 'users', years: 7, end_action: 'anonymise' },
      { record_type: 'claims', years: null, end_action: null },
    ],
  };
  it('puts unset rules first and warns about them', async () => {
    session(as, { 'GET /retention-rules': () => rules });
    renderApp('/platform/retention-rules');
    expect(await screen.findByTestId('retention-warning')).toHaveTextContent('1 record type');
    const buttons = await screen.findAllByTestId(/set-rule-/);
    expect(buttons[0]).toHaveAttribute('data-testid', 'set-rule-claims');
  });
  it('checks the years, asks to confirm, then saves the rule', async () => {
    const { calls } = session(as, {
      'GET /retention-rules': () => rules,
      'PUT /retention-rules/claims': () => json({}),
    });
    renderApp('/platform/retention-rules');
    await userEvent.click(nth(await screen.findAllByTestId('set-rule-claims'), 0));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    expect(await screen.findByText(/whole number of years/)).toBeInTheDocument();
    await userEvent.type(screen.getByTestId('rule-years'), '10');
    await userEvent.selectOptions(screen.getByTestId('rule-action'), 'delete');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByText(/older than 10 years will be/)).toBeInTheDocument();
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
        years: 10,
        end_action: 'delete',
      });
    });
  });
  it('returns to the form with the words when the save is refused', async () => {
    session(as, {
      'GET /retention-rules': () => rules,
      'PUT /retention-rules/users': () => json({ code: 'validation_error', title: 'x' }, 422),
    });
    renderApp('/platform/retention-rules');
    await userEvent.click(nth(await screen.findAllByTestId('set-rule-users'), 0));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await userEvent.click(await screen.findByTestId('confirm-ok'));
    await waitFor(() => {
      expect(screen.getAllByTestId('confirm-error').length).toBeGreaterThan(0);
    });
  });
});

describe('Platform users and audit log', () => {
  it('manages platform users with the shared people list', async () => {
    session(as, { 'GET /platform/users': () => page([]) });
    renderApp('/platform/users');
    expect((await screen.findAllByText('No Platform users yet'))[0]).toBeInTheDocument();
    expect(screen.getByTestId('add-user')).toHaveTextContent('Add Platform user');
  });
});
