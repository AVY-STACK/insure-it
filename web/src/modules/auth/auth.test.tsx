import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { companyUser, json, mockApi, renderApp, storageDump } from '@/test/utils';
import { normaliseAlias } from './schemas';

const noSession = { 'POST /auth/refresh': () => json({ title: 'Unauthorised' }, 401) };

async function fillCompany(user: ReturnType<typeof userEvent.setup>, password = 'Passw0rd!') {
  await user.type(screen.getByTestId('alias-input'), 'compa');
  await user.type(screen.getByTestId('email-input'), 'asha@example.test');
  await user.type(screen.getByTestId('password-input'), password);
}

describe('normaliseAlias', () => {
  it('uppercases, strips non-alphanumerics and caps at 10', () => {
    expect(normaliseAlias('ab-c 1_2')).toBe('ABC12');
    expect(normaliseAlias('abcdefghijklmno')).toBe('ABCDEFGHIJ');
  });
});

describe('sign-in page (spec 4.2)', () => {
  it('defaults to Company with alias, email and password', async () => {
    mockApi(noSession);
    renderApp('/sign-in');
    expect(
      await screen.findByRole('heading', { name: 'Sign in to Insure-IT' }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Sign in as')).toHaveValue('company');
    expect(screen.getByLabelText('Company alias')).toBeInTheDocument();
    expect(screen.getByLabelText('Email')).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password');
    expect(screen.getByRole('link', { name: 'Forgot password?' })).toBeInTheDocument();
  });

  it('offers exactly Company, Group and Platform', async () => {
    mockApi(noSession);
    renderApp('/sign-in');
    const select = await screen.findByLabelText('Sign in as');
    expect([...select.querySelectorAll('option')].map((o) => o.textContent)).toEqual([
      'Company',
      'Group',
      'Platform',
    ]);
  });

  it('changes fields with the tier, clears alias and password, keeps email', async () => {
    mockApi(noSession);
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByLabelText('Sign in as');
    await fillCompany(user);

    await user.selectOptions(screen.getByLabelText('Sign in as'), 'group');
    expect(screen.getByLabelText('Group alias')).toHaveValue('');
    expect(screen.getByLabelText('Email')).toHaveValue('asha@example.test');
    expect(screen.getByLabelText('Password')).toHaveValue('');

    await user.selectOptions(screen.getByLabelText('Sign in as'), 'platform');
    expect(screen.queryByTestId('alias-input')).toBeNull();
    expect(screen.getByLabelText('Email')).toHaveValue('asha@example.test');
  });

  it('uppercases the alias as the user types and limits it to 10 letters and digits', async () => {
    mockApi(noSession);
    const user = userEvent.setup();
    renderApp('/sign-in');
    const alias = await screen.findByTestId('alias-input');
    await user.type(alias, 'ab-c1 d2efghijkl');
    expect(alias).toHaveValue('ABC1D2EFGH');
  });

  it('has an eye button with aria-label and aria-pressed', async () => {
    mockApi(noSession);
    const user = userEvent.setup();
    renderApp('/sign-in');
    const toggle = await screen.findByRole('button', { name: 'Show password' });
    expect(toggle).toHaveAttribute('aria-pressed', 'false');
    await user.click(toggle);
    expect(screen.getByRole('button', { name: 'Hide password' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'text');
  });

  it('validates on submit and sends nothing', async () => {
    const { calls } = mockApi(noSession);
    const user = userEvent.setup();
    renderApp('/sign-in');
    await user.click(await screen.findByTestId('sign-in-submit'));
    expect(await screen.findByText('Enter your company alias.')).toBeInTheDocument();
    expect(screen.getByText('Enter your email.')).toBeInTheDocument();
    expect(screen.getByText('Enter your password.')).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/auth/sign-in')).toBe(false);
  });

  it('shows the same message whichever detail was wrong', async () => {
    const statuses = [401, 404, 422, 403];
    for (const status of statuses) {
      let n = 0;
      mockApi({
        ...noSession,
        'POST /auth/sign-in': () =>
          json({ title: `detail ${String(++n)}`, detail: 'Unknown alias' }, status),
      });
      const user = userEvent.setup();
      const { unmount } = renderApp('/sign-in');
      await screen.findByTestId('alias-input');
      await fillCompany(user);
      await user.click(screen.getByTestId('sign-in-submit'));
      expect(await screen.findByTestId('form-error')).toHaveTextContent(
        'Sign-in details are not correct.',
      );
      expect(screen.getByLabelText('Password')).toHaveValue('');
      unmount();
    }
  });

  it('says how long to wait when rate limited, and when offline', async () => {
    let mode: 'limit' | 'net' = 'limit';
    const { fetchMock } = mockApi({
      ...noSession,
      'POST /auth/sign-in': () => json({ title: 'Too many' }, 429, { 'retry-after': '120' }),
    });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByTestId('alias-input');
    await fillCompany(user);
    await user.click(screen.getByTestId('sign-in-submit'));
    expect(await screen.findByTestId('form-error')).toHaveTextContent(
      'Too many attempts. Try again in 2 minutes.',
    );

    mode = 'net';
    fetchMock.mockRejectedValueOnce(new TypeError('offline'));
    await user.type(screen.getByTestId('password-input'), 'x');
    await user.click(screen.getByTestId('sign-in-submit'));
    await waitFor(() => {
      expect(screen.getByTestId('form-error')).toHaveTextContent('Could not reach Insure-IT.');
    });
    expect(mode).toBe('net');
  });

  it('does not send an alias for Platform', async () => {
    const { calls } = mockApi({ ...noSession, 'POST /auth/sign-in': () => json({}, 401) });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await user.selectOptions(await screen.findByLabelText('Sign in as'), 'platform');
    await user.type(screen.getByTestId('email-input'), 'ops@example.test');
    await user.type(screen.getByTestId('password-input'), 'x');
    await user.click(screen.getByTestId('sign-in-submit'));
    await screen.findByTestId('form-error');
    const body = calls.find((c) => c.path === '/auth/sign-in')?.body as Record<string, unknown>;
    expect(body).toMatchObject({ tier: 'platform', email: 'ops@example.test' });
    expect(body.alias).toBeUndefined();
  });

  it('goes password, then 6-digit code, then the app, with the token only in memory', async () => {
    const { calls } = mockApi({
      ...noSession,
      'POST /auth/sign-in': () => ({ next: 'totp', challenge_token: 'step1' }),
      'POST /auth/mfa/verify': () => ({ access_token: 'access-abc' }),
      'GET /me': () => companyUser,
      'GET /notifications': () => ({ items: [], unread_count: 0 }),
    });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByTestId('alias-input');
    await fillCompany(user);
    await user.click(screen.getByTestId('sign-in-submit'));

    expect(await screen.findByRole('heading', { name: 'Enter your code' })).toBeInTheDocument();
    const code = screen.getByLabelText('6-digit code');
    expect(code).toHaveAttribute('inputmode', 'numeric');
    expect(code).toHaveAttribute('autocomplete', 'one-time-code');
    await user.type(code, '12345');
    await user.click(screen.getByTestId('totp-submit'));
    expect(await screen.findByText('Enter the 6-digit code.')).toBeInTheDocument();
    await user.type(code, '6');
    await user.click(screen.getByTestId('totp-submit'));

    expect(await screen.findByTestId('scope-label')).toHaveTextContent('Group A › Company A');
    expect(calls.find((c) => c.path === '/auth/mfa/verify')?.body).toEqual({
      challenge_token: 'step1',
      code: '123456',
    });
    expect(calls.find((c) => c.path === '/me')?.headers.get('authorization')).toBe(
      'Bearer access-abc',
    );
    for (const store of [window.localStorage, window.sessionStorage]) {
      expect(storageDump(store)).not.toContain('access-abc');
      expect(storageDump(store)).not.toContain('step1');
    }
  });

  it('offers a recovery code and explains a wrong one', async () => {
    mockApi({
      ...noSession,
      'POST /auth/sign-in': () => ({ next: 'totp', challenge_token: 'step1' }),
      'POST /auth/mfa/verify': () => json({ title: 'Invalid' }, 401),
    });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByTestId('alias-input');
    await fillCompany(user);
    await user.click(screen.getByTestId('sign-in-submit'));

    await user.click(await screen.findByRole('button', { name: 'Use a recovery code' }));
    expect(screen.getByRole('heading', { name: 'Enter a recovery code' })).toBeInTheDocument();
    expect(screen.getByText('Each code works once.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Recovery code'), 'abcd-efgh');
    await user.click(screen.getByTestId('recovery-submit'));
    expect(await screen.findByTestId('form-error')).toHaveTextContent(
      'That recovery code is not correct or has been used.',
    );

    await user.click(screen.getByRole('button', { name: 'Use your authenticator app' }));
    await user.type(screen.getByLabelText('6-digit code'), '000000');
    await user.click(screen.getByTestId('totp-submit'));
    expect(await screen.findByTestId('form-error')).toHaveTextContent(
      'That code is not correct. Try the newest code in your app.',
    );
  });

  it('can go back from the code step', async () => {
    mockApi({ ...noSession, 'POST /auth/sign-in': () => ({ next: 'totp', challenge_token: 's' }) });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByTestId('alias-input');
    await fillCompany(user);
    await user.click(screen.getByTestId('sign-in-submit'));
    await user.click(await screen.findByRole('button', { name: 'Back to sign in' }));
    expect(
      await screen.findByRole('heading', { name: 'Sign in to Insure-IT' }),
    ).toBeInTheDocument();
  });

  it('shows the paused-company message only when the API says so', async () => {
    mockApi({
      ...noSession,
      'POST /auth/sign-in': () => ({ next: 'totp', challenge_token: 's' }),
      'POST /auth/mfa/verify': () => json({ title: 'Blocked', code: 'company_paused' }, 403),
    });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByTestId('alias-input');
    await fillCompany(user);
    await user.click(screen.getByTestId('sign-in-submit'));
    await user.type(await screen.findByLabelText('6-digit code'), '123456');
    await user.click(screen.getByTestId('totp-submit'));
    expect(await screen.findByTestId('form-error')).toHaveTextContent(
      'Access for your company is paused. Contact your Group Admin.',
    );
  });

  it('sends a person with no session to sign-in from any app URL', async () => {
    mockApi(noSession);
    const { router } = renderApp('/policies');
    await screen.findByRole('heading', { name: 'Sign in to Insure-IT' });
    expect(router.state.location.pathname).toBe('/sign-in');
  });
});

describe('MFA set-up', () => {
  it('sends a person with no step-one token back to sign-in', async () => {
    mockApi(noSession);
    const { router } = renderApp('/mfa-setup');
    await screen.findByRole('heading', { name: 'Sign in to Insure-IT' });
    expect(router.state.location.pathname).toBe('/sign-in');
  });

  it('shows the key and QR, then ten recovery codes, then finishes only when saved', async () => {
    mockApi({
      ...noSession,
      'POST /auth/sign-in': () => ({ next: 'mfa_setup', challenge_token: 'step1' }),
      'POST /auth/mfa/setup': () => ({
        secret: 'JBSWY3DPEHPK3PXP',
        otpauth_uri: 'otpauth://totp/Insure-IT:a?secret=JBSWY3DPEHPK3PXP',
      }),
      'POST /auth/mfa/setup/confirm': () => ({
        access_token: 'acc',
        recovery_codes: Array.from({ length: 10 }, (_, i) => `code-${String(i)}`),
      }),
      'GET /me': () => companyUser,
      'GET /notifications': () => ({ items: [], unread_count: 0 }),
    });
    const user = userEvent.setup();
    renderApp('/sign-in');
    await screen.findByTestId('alias-input');
    await fillCompany(user);
    await user.click(screen.getByTestId('sign-in-submit'));

    expect(
      await screen.findByRole('heading', { name: 'Set up two-step sign-in' }),
    ).toBeInTheDocument();
    expect(await screen.findByAltText('QR code for your authenticator app')).toBeInTheDocument();
    expect(screen.getByText('Cannot scan it?')).toBeInTheDocument();
    expect(screen.getByTestId('mfa-secret')).toHaveTextContent('JBSWY3DPEHPK3PXP');

    await user.type(screen.getByLabelText('6-digit code'), '123456');
    await user.click(screen.getByTestId('mfa-verify'));
    expect(
      await screen.findByRole('heading', { name: 'Save your recovery codes' }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(10);
    expect(screen.getByTestId('mfa-finish')).toBeDisabled();
    await user.click(screen.getByLabelText('I have saved my recovery codes'));
    await user.click(screen.getByTestId('mfa-finish'));
    expect(await screen.findByRole('heading', { name: 'You are all set.' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Go to dashboard' }));
    expect(await screen.findByTestId('scope-label')).toBeInTheDocument();
  });
});

describe('forgot and reset password', () => {
  it('always answers the same, whatever the API says', async () => {
    mockApi({ ...noSession, 'POST /auth/password/forgot': () => json({}, 202) });
    const user = userEvent.setup();
    renderApp('/forgot-password');
    await user.type(await screen.findByTestId('alias-input'), 'compa');
    await user.type(screen.getByTestId('email-input'), 'x@example.test');
    await user.click(screen.getByTestId('forgot-submit'));
    expect(await screen.findByTestId('forgot-sent')).toHaveTextContent(
      'If those details match an account, we have sent a reset link to the email address.',
    );
  });

  it('reads the token from the fragment, scrubs it from the URL and posts it in the body', async () => {
    const { calls } = mockApi({
      ...noSession,
      'GET /auth/password/rules': () => ({ rules: ['At least 12 characters'] }),
      'POST /auth/password/reset': () => new Response(null, { status: 204 }),
    });
    window.history.replaceState(null, '', '/reset-password#t=reset-token-123');
    const user = userEvent.setup();
    renderApp('/reset-password');
    expect(window.location.hash).toBe('');
    expect(await screen.findByText('At least 12 characters')).toBeInTheDocument();

    await user.type(screen.getByTestId('new-password'), 'Aa1!aaaaaaaa');
    await user.type(screen.getByTestId('confirm-password'), 'different');
    await user.click(screen.getByTestId('new-password-submit'));
    expect(await screen.findByText('The passwords do not match.')).toBeInTheDocument();

    await user.clear(screen.getByTestId('confirm-password'));
    await user.type(screen.getByTestId('confirm-password'), 'Aa1!aaaaaaaa');
    await user.click(screen.getByTestId('new-password-submit'));
    expect(
      await screen.findByText('Password changed. Sign in with your new password.'),
    ).toBeInTheDocument();
    const post = calls.find((c) => c.path === '/auth/password/reset');
    expect(post?.body).toEqual({ token: 'reset-token-123', password: 'Aa1!aaaaaaaa' });
    expect(calls.every((c) => !c.path.includes('reset-token-123'))).toBe(true);
  });

  it('says the link is dead when there is no token', async () => {
    mockApi(noSession);
    window.history.replaceState(null, '', '/reset-password');
    renderApp('/reset-password');
    expect(await screen.findByTestId('reset-expired')).toHaveTextContent(
      'This reset link has expired or has been used.',
    );
    expect(screen.getByRole('link', { name: 'Send a new link' })).toBeInTheDocument();
  });
});

describe('accept invite', () => {
  it('shows the invited email read-only, then goes on to MFA set-up', async () => {
    const { calls } = mockApi({
      ...noSession,
      'POST /auth/invite/info': () => ({ email: 'new@example.test', scope_name: 'Company A' }),
      'GET /auth/password/rules': () => ({ rules: [] }),
      'POST /auth/invite/accept': () => ({ challenge_token: 'step1' }),
      'POST /auth/mfa/setup': () => ({ secret: 'ABC', otpauth_uri: 'otpauth://totp/x?secret=ABC' }),
    });
    window.history.replaceState(null, '', '/accept-invite#t=invite-tok');
    const user = userEvent.setup();
    renderApp('/accept-invite');
    expect(await screen.findByText('You have been invited to join Company A.')).toBeInTheDocument();
    expect(screen.getByText('new@example.test')).toBeInTheDocument();
    expect(window.location.hash).toBe('');

    await user.type(screen.getByTestId('new-password'), 'Aa1!aaaaaaaa');
    await user.type(screen.getByTestId('confirm-password'), 'Aa1!aaaaaaaa');
    await user.click(screen.getByTestId('new-password-submit'));
    expect(
      await screen.findByRole('heading', { name: 'Set up two-step sign-in' }),
    ).toBeInTheDocument();
    expect(calls.find((c) => c.path === '/auth/invite/accept')?.body).toEqual({
      token: 'invite-tok',
      password: 'Aa1!aaaaaaaa',
    });
  });

  it('shows one message for expired, used or missing invites, with no retry', async () => {
    mockApi({ ...noSession, 'POST /auth/invite/info': () => json({ title: 'Gone' }, 410) });
    window.history.replaceState(null, '', '/accept-invite#t=old');
    renderApp('/accept-invite');
    expect(await screen.findByTestId('invite-dead')).toHaveTextContent(
      'This invite has expired or has been used. Ask your admin for a new one.',
    );
    expect(screen.queryByTestId('new-password-form')).toBeNull();
  });
});

describe('focus on a failed submit', () => {
  it('goes to the first invalid field in screen order, not registration order', async () => {
    mockApi(noSession);
    const user = userEvent.setup();
    renderApp('/sign-in');
    await user.click(await screen.findByTestId('sign-in-submit'));
    await screen.findByText('Enter your password.');
    expect(screen.getByTestId('alias-input')).toHaveFocus();

    await user.type(screen.getByTestId('alias-input'), 'compa');
    await user.click(screen.getByTestId('sign-in-submit'));
    await waitFor(() => {
      expect(screen.getByTestId('email-input')).toHaveFocus();
    });

    await user.type(screen.getByTestId('email-input'), 'a@example.test');
    await user.click(screen.getByTestId('sign-in-submit'));
    await waitFor(() => {
      expect(screen.getByTestId('password-input')).toHaveFocus();
    });
  });

  it('does the same on forgot-password', async () => {
    mockApi(noSession);
    const user = userEvent.setup();
    renderApp('/forgot-password');
    await user.click(await screen.findByTestId('forgot-submit'));
    await waitFor(() => {
      expect(screen.getByTestId('alias-input')).toHaveFocus();
    });
  });
});
