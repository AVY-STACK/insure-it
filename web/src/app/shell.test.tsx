import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { CurrentUser } from '@/lib/api/models';
import { companyUser, json, mockApi, nth, renderApp } from '@/test/utils';
import { buildNav, canSee, companyScreensAvailable, scopeLabel } from './navModel';
import { companyRoutes, platformRoutes } from './routes';

const session = (user: CurrentUser, extra: Record<string, () => unknown> = {}) =>
  mockApi({
    'POST /auth/refresh': () => ({ access_token: 'acc' }),
    'GET /me': () => user,
    'GET /notifications': () => ({ items: [], unread_count: 0 }),
    ...extra,
  });

const groupUser: CurrentUser = {
  ...companyUser,
  tier: 'group',
  is_admin: true,
  company: null,
  permissions: [],
};
const platformUser: CurrentUser = {
  ...companyUser,
  tier: 'platform',
  is_admin: true,
  group: null,
  company: null,
  permissions: [],
};

afterEach(() => {
  vi.useRealTimers();
});

describe('nav model', () => {
  it('shows a company user only what their permissions allow', () => {
    const labels = buildNav(companyUser, { name: 'Company A' }).flatMap((s) =>
      s.items.map((i) => i.label),
    );
    expect(labels).toEqual([
      'Dashboard',
      'Policies',
      'Incidents',
      'Templates',
      'Company documents',
    ]);
  });
  it('shows a Company Admin everything including Users and access', () => {
    const labels = buildNav({ ...companyUser, is_admin: true }, null).flatMap((s) =>
      s.items.map((i) => i.label),
    );
    expect(labels).toEqual([
      'Dashboard',
      'Policies',
      'Incidents',
      'Claims',
      'Templates',
      'Data sources',
      'Company documents',
      'Users and access',
    ]);
  });
  it('gives a Group Admin the group screens, and company screens only after choosing a company', () => {
    const before = buildNav(groupUser, null).flatMap((s) => s.items.map((i) => i.label));
    expect(before).toEqual(['Overview', 'Companies', 'Group admins']);
    const after = buildNav(groupUser, { name: 'Company A' });
    expect(after.at(-1)?.label).toBe('Company A');
    expect(after.flatMap((s) => s.items.map((i) => i.label))).toContain('Policies');
  });
  it('gives Platform its own list, with Setup grouped, and no company screens outside a grant', () => {
    const nav = buildNav(platformUser, null);
    expect(nav.map((s) => s.label)).toEqual([null, 'Setup', null]);
    expect(nav[1]?.items).toHaveLength(6);
    expect(nav.flatMap((s) => s.items.map((i) => i.label))).not.toContain('Policies');
    expect(companyScreensAvailable(platformUser, false)).toBe(false);
    expect(
      companyScreensAvailable(
        {
          ...platformUser,
          support_session: {
            company_name: 'A',
            mode: 'read_only',
            ends_at: '2026-12-19T10:00:00Z',
          },
        },
        false,
      ),
    ).toBe(true);
  });
  it('covers every route in the table', () => {
    expect(companyRoutes.every((r) => canSee(r, { ...companyUser, is_admin: true }))).toBe(true);
    expect(platformRoutes.length).toBe(12);
  });
  it('labels the scope', () => {
    expect(scopeLabel(companyUser, { name: 'Company A' })).toBe('Group A › Company A');
    expect(scopeLabel(groupUser, null)).toBe('Group A');
    expect(scopeLabel(groupUser, { name: 'Company B' })).toBe('Group A › Company B');
    expect(scopeLabel(platformUser, null)).toBe('Platform');
  });
});

describe('app shell', () => {
  it('shows scope, the permitted nav, a skip link and the main landmark', async () => {
    session(companyUser);
    renderApp('/policies');
    expect(await screen.findByTestId('scope-label')).toHaveTextContent('Group A › Company A');
    const nav = screen.getByTestId('side-nav');
    expect(within(nav).getByRole('link', { name: 'Policies' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).queryByRole('link', { name: 'Claims' })).toBeNull();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute(
      'href',
      '#main',
    );
    expect(screen.getByRole('main')).toBeInTheDocument();
    await waitFor(() => {
      expect(document.title).toBe('Policies · Insure-IT');
    });
  });

  it('collapses the nav to icons and remembers it', async () => {
    session(companyUser);
    const user = userEvent.setup();
    renderApp('/');
    await screen.findByTestId('side-nav');
    await user.click(screen.getByTestId('nav-collapse'));
    expect(screen.getByRole('button', { name: 'Expand navigation' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(
      within(screen.getByTestId('side-nav')).getByRole('link', { name: 'Policies' }),
    ).toHaveAttribute('title', 'Policies');
    expect(window.localStorage.getItem('insureit.navCollapsed')).toBe('1');
  });

  it('opens the phone menu as a dialog and closes it after navigating', async () => {
    session(companyUser);
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('open-menu'));
    const menu = screen.getByTestId('mobile-menu');
    expect(menu).toHaveAttribute('open');
    await user.click(within(menu).getByRole('link', { name: 'Policies' }));
    await waitFor(() => {
      expect(screen.getByTestId('mobile-menu')).not.toHaveAttribute('open');
    });
  });

  it('keeps a company user out of group and platform screens', async () => {
    session(companyUser);
    const { router } = renderApp('/platform');
    await screen.findByTestId('scope-label');
    expect(router.state.location.pathname).toBe('/');
  });

  it('hides a company screen the person has no permission for, with the standard message', async () => {
    session(companyUser);
    renderApp('/claims');
    expect(await screen.findByTestId('not-found')).toHaveTextContent(
      'We could not find this page. It may have been removed, or you may not have access.',
    );
  });

  it('shows an honest "not built yet" state and no table or numbers', async () => {
    session({ ...companyUser, is_admin: true });
    renderApp('/incidents');
    expect(await screen.findByText('Incidents is not built yet')).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('gives every other tier its own landing screen', async () => {
    session(platformUser, {
      'GET /platform/overview': () => ({
        groups_active: 1,
        groups_inactive: 0,
        companies: 2,
        subscriptions_requested: 0,
        active_support_grants: 0,
        retention_rules_unset: 0,
        notice_published: true,
        subscriptions_ending_30_days: [],
      }),
    });
    renderApp('/platform');
    expect(await screen.findByRole('heading', { name: 'Platform overview' })).toBeInTheDocument();
    expect(screen.getByTestId('scope-label')).toHaveTextContent('Platform');
  });

  it('asks a Group Admin to choose a company before company screens', async () => {
    session(groupUser, {
      'GET /group/companies': () => ({ items: [{ id: 'c1', name: 'Company A', alias: 'COMPA' }] }),
    });
    const user = userEvent.setup();
    renderApp('/policies');
    expect(await screen.findByTestId('choose-company')).toBeInTheDocument();
    const select = await screen.findByTestId('company-switcher');
    await within(select).findByRole('option', { name: 'Company A' });
    await user.selectOptions(select, 'c1');
    expect(await screen.findByTestId('screen-C1')).toBeInTheDocument();
    expect(screen.getByTestId('scope-label')).toHaveTextContent('Group A › Company A');
  });

  it('sends the chosen company on every later call', async () => {
    const { calls } = session(groupUser, {
      'GET /group/companies': () => ({ items: [{ id: 'c1', name: 'Company A', alias: 'COMPA' }] }),
    });
    const user = userEvent.setup();
    renderApp('/group');
    const select = await screen.findByTestId('company-switcher');
    await within(select).findByRole('option', { name: 'Company A' });
    await user.selectOptions(select, 'c1');
    await waitFor(() => {
      const last = calls.filter((c) => c.path === '/notifications').at(-1);
      expect(last?.headers.get('x-company-id')).toBe('c1');
    });
  });

  it('shows the support-session banner for Platform inside a grant', async () => {
    session({
      ...platformUser,
      support_session: {
        company_name: 'Company A',
        mode: 'read_only',
        ends_at: '2026-12-18T12:30:00Z',
      },
    });
    renderApp('/platform');
    expect(await screen.findByTestId('support-banner')).toHaveTextContent(
      'Support session: Company A · Read only · ends 18 Dec 2026, 6:00 pm IST',
    );
  });

  it('shows no banner without a grant', async () => {
    session(platformUser);
    renderApp('/platform');
    await screen.findByTestId('scope-label');
    expect(screen.queryByTestId('support-banner')).toBeNull();
  });

  it('signs out from the user menu', async () => {
    const { calls } = session(companyUser, {
      'POST /auth/sign-out': () => new Response(null, { status: 204 }),
    });
    const user = userEvent.setup();
    const { router } = renderApp('/');
    await user.click(await screen.findByTestId('user-menu'));
    expect(screen.getByRole('link', { name: 'My profile' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'My privacy' })).toBeInTheDocument();
    await user.click(screen.getByTestId('menu-sign-out'));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/sign-in');
    });
    expect(calls.some((c) => c.path === '/auth/sign-out')).toBe(true);
  });

  it('closes the user menu with Escape and returns focus to its button', async () => {
    session(companyUser);
    const user = userEvent.setup();
    renderApp('/');
    const button = await screen.findByTestId('user-menu');
    await user.click(button);
    await user.keyboard('{Escape}');
    expect(screen.queryByTestId('menu-profile')).toBeNull();
    expect(button).toHaveFocus();
  });
});

describe('theme', () => {
  it('toggles light and dark, saves locally and to the server, and the label names the next mode', async () => {
    const { calls } = session(companyUser, { 'PATCH /me/preferences': () => ({}) });
    const user = userEvent.setup();
    renderApp('/');
    const toggle = await screen.findByTestId('theme-toggle');
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(toggle).toHaveAccessibleName('Switch to dark mode');
    await user.click(toggle);
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(window.localStorage.getItem('insureit.theme')).toBe('dark');
    expect(screen.getByTestId('theme-toggle')).toHaveAccessibleName('Switch to light mode');
    await waitFor(() => {
      expect(calls.find((c) => c.path === '/me/preferences')?.body).toEqual({ theme: 'dark' });
    });
  });

  it('reverts and says so when the save fails', async () => {
    session(companyUser, { 'PATCH /me/preferences': () => json({ title: 'Boom' }, 500) });
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('theme-toggle'));
    expect(await screen.findByText('Could not save your choice. Try again.')).toBeInTheDocument();
    await waitFor(() => {
      expect(document.documentElement.dataset.theme).toBe('light');
    });
  });

  it('applies the saved preference after sign-in', async () => {
    session({ ...companyUser, theme_preference: 'dark' });
    renderApp('/');
    await screen.findByTestId('scope-label');
    expect(document.documentElement.dataset.theme).toBe('dark');
  });

  it('works on the sign-in page without calling the server', async () => {
    const { calls } = mockApi({ 'POST /auth/refresh': () => json({}, 401) });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await user.click(await screen.findByTestId('theme-toggle'));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(calls.some((c) => c.path === '/me/preferences')).toBe(false);
  });
});

describe('notification bell', () => {
  const items = [
    {
      id: 'n1',
      title: 'Renewal in 30 days',
      body: 'Policy POL-001',
      link: '/policies/p1',
      created_at: '2026-12-18T10:35:00Z',
      read_at: null,
    },
    {
      id: 'n2',
      title: 'Old news',
      body: 'Read already',
      link: null,
      created_at: '2026-12-17T10:35:00Z',
      read_at: '2026-12-17T11:00:00Z',
    },
  ];

  it('shows the unread count in its accessible name and caps at 99+', async () => {
    session(companyUser, { 'GET /notifications': () => ({ items, unread_count: 150 }) });
    renderApp('/');
    const bell = await screen.findByRole('button', { name: 'Notifications, 150 unread' });
    expect(within(bell).getByTestId('notification-count')).toHaveTextContent('99+');
  });

  it('lists notifications with an Unread marker and marks one read when opened', async () => {
    let unread = 1;
    const { calls } = session(companyUser, {
      'GET /notifications': () => ({ items, unread_count: unread }),
      'POST /notifications/n1/read': () => {
        unread = 0;
        return {};
      },
    });
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('notification-bell'));
    const rows = await screen.findAllByTestId('notification-item');
    expect(rows).toHaveLength(2);
    expect(within(nth(rows, 0)).getByText('Unread')).toBeInTheDocument();
    expect(within(nth(rows, 1)).queryByText('Unread')).toBeNull();
    expect(within(nth(rows, 0)).getByText('18 Dec 2026, 4:05 pm IST')).toBeInTheDocument();
    await user.click(within(nth(rows, 0)).getByRole('link'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/notifications/n1/read')).toBe(true);
    });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Notifications' })).toBeInTheDocument();
    });
  });

  it('marks all as read', async () => {
    const { calls } = session(companyUser, {
      'GET /notifications': () => ({ items, unread_count: 3 }),
      'POST /notifications/read-all': () => ({}),
    });
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('notification-bell'));
    await user.click(await screen.findByTestId('mark-all-read'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/notifications/read-all')).toBe(true);
    });
  });

  it('says so when there is nothing', async () => {
    session(companyUser);
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('notification-bell'));
    expect(await screen.findByText('No notifications. All quiet.')).toBeInTheDocument();
  });

  it('says so when loading notifications fails', async () => {
    session(companyUser, { 'GET /notifications': () => json({ title: 'x' }, 400) });
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('notification-bell'));
    expect(await screen.findByText('Could not load notifications. Try again.')).toBeInTheDocument();
  });

  it('only follows links that stay inside the app', async () => {
    session(companyUser, {
      'GET /notifications': () => ({
        items: [{ ...items[0], id: 'x', link: 'https://evil.example/phish' }],
        unread_count: 1,
      }),
    });
    const user = userEvent.setup();
    renderApp('/');
    await user.click(await screen.findByTestId('notification-bell'));
    await screen.findByTestId('notification-item');
    expect(screen.queryByRole('link', { name: /Renewal/ })).toBeNull();
  });

  it('polls every 60 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { calls } = session(companyUser);
    renderApp('/');
    await screen.findByTestId('notification-bell');
    const count = () => calls.filter((c) => c.path === '/notifications').length;
    const before = count();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(59_000);
    });
    expect(count()).toBe(before);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    await waitFor(() => {
      expect(count()).toBe(before + 1);
    });
  });
});
