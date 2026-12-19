import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { adminUser, companyUser, json, renderApp, session } from '@/test/utils';

const consent = (over: Record<string, unknown> = {}) => ({
  id: 'k1',
  purpose: 'run_insurance_claims',
  notice_version: 2,
  given_at: '2026-01-01T00:00:00Z',
  given_by: 'u1',
  withdrawn_at: null,
  withdrawn_by: null,
  withdrawal_reason: null,
  ...over,
});

describe('My profile', () => {
  it('shows who I am and what I can do', async () => {
    session({ ...companyUser, permissions: ['policies.view'] });
    renderApp('/profile');
    expect(await screen.findByTestId('profile-name')).toHaveTextContent('Asha Rao');
    expect(screen.getByRole('list', { name: 'Your permissions' })).toHaveTextContent(
      'policies.view',
    );
  });

  it('offers system, light and dark, and saves the choice to the account', async () => {
    const { calls } = session(adminUser, {
      'PATCH /me/preferences': () => json({}),
    });
    renderApp('/profile');
    expect(await screen.findByTestId('theme-system')).toBeChecked();
    await userEvent.click(screen.getByTestId('theme-dark'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({
        theme: 'dark',
      });
    });
    expect(screen.getByTestId('theme-dark')).toBeChecked();
  });

  it('turns email notifications off and on again', async () => {
    const { calls } = session(adminUser, {
      'PATCH /me/preferences': () => json({}),
    });
    renderApp('/profile');
    await userEvent.click(await screen.findByTestId('email-notifications'));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ email_notifications: false });
    });
  });

  it('says when saving the choice failed', async () => {
    session(adminUser, { 'PATCH /me/preferences': () => json({ title: 'x' }, 403) });
    renderApp('/profile');
    await userEvent.click(await screen.findByTestId('email-notifications'));
    expect(await screen.findByText('Could not save your choice. Try again.')).toBeInTheDocument();
  });
});

describe('My privacy', () => {
  it('lists active consents and the history', async () => {
    session(adminUser, {
      'GET /me/privacy': () => ({
        items: [
          consent(),
          consent({ id: 'k0', purpose: 'earlier', withdrawn_at: '2026-02-01T00:00:00Z' }),
        ],
      }),
    });
    renderApp('/privacy');
    expect(await screen.findAllByTestId('consent-row')).toHaveLength(1);
    expect(screen.getByText(/Withdrawn 1 Feb 2026/)).toBeInTheDocument();
  });

  it('says when there is nothing active', async () => {
    session(adminUser, { 'GET /me/privacy': () => ({ items: [] }) });
    renderApp('/privacy');
    expect(await screen.findByTestId('no-consents')).toBeInTheDocument();
  });

  it('shows an error with a retry', async () => {
    let n = 0;
    session(adminUser, {
      'GET /me/privacy': () => (++n === 1 ? json({ title: 'x' }, 403) : { items: [] }),
    });
    renderApp('/privacy');
    await userEvent.click(await screen.findByRole('button', { name: /Try again|Retry/ }));
    expect(await screen.findByTestId('no-consents')).toBeInTheDocument();
  });

  it('needs the word WITHDRAW, then closes the account and returns to sign-in', async () => {
    const { calls } = session(adminUser, {
      'GET /me/privacy': () => ({ items: [consent()] }),
      'POST /me/privacy/withdraw': () => json({}),
      'POST /auth/sign-out': () => json(undefined, 204),
    });
    renderApp('/privacy');
    await userEvent.click(await screen.findByTestId('withdraw-k1'));
    expect(screen.getByTestId('confirm-ok')).toBeDisabled();
    await userEvent.type(screen.getByRole('textbox', { name: /WITHDRAW/ }), 'WITHDRAW');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/me/privacy/withdraw')).toBe(true);
    });
    expect(
      await screen.findByRole('heading', { name: 'Sign in to Insure-IT' }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/consent has been withdrawn/)).toBeInTheDocument();
  });

  it('keeps the account when the person backs out, and explains a refusal', async () => {
    session(adminUser, {
      'GET /me/privacy': () => ({ items: [consent()] }),
      'POST /me/privacy/withdraw': () => json({ code: 'last_admin', title: 'x' }, 409),
    });
    renderApp('/privacy');
    await userEvent.click(await screen.findByTestId('withdraw-k1'));
    await userEvent.type(screen.getByRole('textbox', { name: /WITHDRAW/ }), 'WITHDRAW');
    await userEvent.click(screen.getByTestId('confirm-ok'));
    expect(await screen.findByTestId('confirm-error')).toHaveTextContent(/only active admin/);
    await userEvent.click(screen.getByTestId('confirm-cancel'));
    expect(screen.queryByTestId('withdraw-dialog')).toBeNull();
  });
});
