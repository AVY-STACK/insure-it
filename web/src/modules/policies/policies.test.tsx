import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { adminUser, companyUser, renderApp, session } from '@/test/utils';

const policy = {
  id: 'p1',
  policy_no: 'FIRE-001',
  policy_type_id: 't1',
  type_name: 'Fire',
  insurer_id: 'i1',
  insurer_name: 'Insurer A',
  period_from: '2026-04-01',
  period_to: '2027-03-31',
  sum_insured: '50000000.00',
  premium_total: '100000.00',
  status: 'active',
  plant_ids: [],
  created_at: '2026-04-01T00:00:00Z',
};
const lists = {
  'GET /policy-types': () => ({ items: [], next_cursor: null }),
  'GET /insurers': () => ({ items: [], next_cursor: null }),
  'GET /plants': () => ({ items: [], next_cursor: null }),
};

describe('policies', () => {
  it('lists policies with a link to each and no Add button without policies.edit', async () => {
    session(companyUser, {
      ...lists,
      'GET /policies': () => ({ items: [policy], next_cursor: null }),
    });
    renderApp('/policies');
    const links = await screen.findAllByRole('link', { name: 'FIRE-001' });
    expect(links[0]).toHaveAttribute('href', '/policies/p1');
    expect(screen.queryByTestId('add-policy')).toBeNull();
  });

  it('shows the empty state and the Add button to an admin', async () => {
    session(adminUser, { ...lists, 'GET /policies': () => ({ items: [], next_cursor: null }) });
    renderApp('/policies');
    expect(await screen.findByText('No policies yet')).toBeInTheDocument();
    expect(screen.getAllByTestId('add-policy').length).toBeGreaterThan(0);
  });

  it('shows a policy with its cover', async () => {
    session(companyUser, {
      'GET /policies/p1': () => ({
        ...policy,
        deductible: '0',
        premium_frequency: 'annual',
        register_only: false,
        coverage: [],
        instalments: [],
      }),
    });
    renderApp('/policies/p1');
    expect(await screen.findByText('Fire · FIRE-001')).toBeInTheDocument();
    expect(screen.getByText(/No cover lines yet/)).toBeInTheDocument();
  });
});
