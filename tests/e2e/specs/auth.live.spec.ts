/** The same pages against the real API, database and mail. Nothing here is mocked. */
import { expect, test as base, type Page } from 'playwright/test';
import { expectNoSeriousAxeIssues } from '../support/axe';
import { linkIn, mailsTo, waitForMail } from '../support/mail';
import { nextCode } from '../support/totp';
import { Api, PASSWORD, tenantFor, type Person, type Tenant } from '../support/world';

const test = base.extend<{ tenant: Tenant; user: (name: string) => Person }>({
  // eslint-disable-next-line no-empty-pattern
  tenant: async ({}, use, info) => use(tenantFor(info.project.name)),
  user: async ({ tenant }, use) => use((name) => tenant.invited.find((p) => p.email.startsWith(`${name}@`))!),
});
const REFUSED = 'Sign-in details are not correct.';
const TIER_LABEL = { company: 'Company', group: 'Group', platform: 'Platform' } as const;

async function enterPassword(page: Page, person: Person, change: Partial<Person> = {}): Promise<void> {
  const p = { ...person, ...change };
  await page.goto('/sign-in');
  await page.getByLabel('Sign in as').selectOption({ label: TIER_LABEL[p.tier] });
  if (p.alias) await page.getByLabel(`${TIER_LABEL[p.tier]} alias`).fill(p.alias);
  await page.getByLabel('Email').fill(p.email);
  await page.getByLabel('Password', { exact: true }).fill(p.password);
  await page.getByRole('button', { name: 'Sign in' }).click();
}
const signedIn = (page: Page) => expect(page.getByTestId('notification-bell')).toBeVisible();
async function signIn(page: Page, person: Person): Promise<void> {
  await enterPassword(page, person);
  await page.getByLabel('6-digit code').fill(await nextCode(person.secret));
  await page.getByRole('button', { name: 'Verify' }).click();
  await signedIn(page);
}
/** Refused attempts count per IP too, so a test that makes several of them comes from its own address. */
const fromOwnAddress = (page: Page, last: number) =>
  page.context().setExtraHTTPHeaders({ 'X-Forwarded-For': `10.${onPhone() ? 2 : 1}.1.${last}` });
/** Theme and account items: behind the user menu on a desktop, inside "Open menu" on a phone (by design). */
const onPhone = () => base.info().project.name === 'phone-live';
async function signOut(page: Page): Promise<void> {
  await page.getByTestId(onPhone() ? 'open-menu' : 'user-menu').click();
  await page.getByTestId('menu-sign-out').click();
  await expect(page.getByRole('heading', { name: 'Sign in to Insure-IT' })).toBeVisible();
}

test('AC-03-07, 09, 26, 27: invite, password rules, MFA set-up, recovery code once', async ({
  page,
  user,
}) => {
  const person = user('invitee');
  const link = linkIn(await waitForMail(person.email, /invited/i), '/accept-invite');
  await page.goto(link);
  await expect(page.getByTestId('invite-info')).toContainText(person.email);

  const choose = async (password: string) => {
    await page.getByLabel('New password').fill(password);
    await page.getByLabel('Confirm password').fill(password);
    await page.getByRole('button', { name: 'Create account' }).click();
  };
  await choose('password');
  await expect(page.getByTestId('form-error')).toContainText('at least 12 characters');
  await choose(person.password);

  await page.getByText('Cannot scan it?').click();
  person.secret = (await page.getByTestId('mfa-secret').textContent()) ?? '';
  await page.getByLabel('6-digit code').fill(await nextCode(person.secret));
  await page.getByRole('button', { name: 'Verify' }).click();
  const list = page.getByTestId('recovery-codes').locator('li');
  await expect(list).toHaveCount(10);
  const codes = await list.allTextContents();
  expect(new Set(codes).size).toBe(10);
  await page.getByLabel('I have saved my recovery codes').check();
  await page.getByRole('button', { name: 'Finish' }).click();
  await page.getByRole('button', { name: 'Go to dashboard' }).click();
  await signedIn(page);

  // Tokens stay out of storage; the refresh cookie is out of reach of scripts (AC-03-12).
  const stored = await page.evaluate(() =>
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie]),
  );
  expect(stored).not.toMatch(/eyJ|__Host-rt/);
  const cookie = (await page.context().cookies()).find((c) => c.name === '__Host-rt');
  expect(cookie).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Strict', path: '/' });
  await signOut(page);

  const useRecovery = async () => {
    await enterPassword(page, person);
    await page.getByRole('button', { name: 'Use a recovery code' }).click();
    await page.getByLabel('Recovery code').fill(codes[0]!);
    await page.getByRole('button', { name: 'Verify' }).click();
  };
  await useRecovery();
  await signedIn(page);
  await signOut(page);
  await useRecovery();
  await expect(page.getByTestId('form-error')).toHaveText(
    'That recovery code is not correct or has been used.',
  );

  await page.goto('about:blank');
  await page.goto(link);
  await expect(page.getByTestId('invite-dead')).toBeVisible();
});

for (const tier of ['company', 'group', 'platform'] as const) {
  test(`section 14: sign in as ${tier}, see the shell, sign out (AC-04-05, 06, 14; AC-03-45)`, async ({
    page,
    tenant,
  }) => {
    const person = { company: tenant.companyAdmin, group: tenant.groupAdmin, platform: tenant.platformAdmin }[
      tier
    ];
    await signIn(page, person);
    const scope = {
      company: `${tenant.group} › ${tenant.companyName}`,
      group: tenant.group,
      platform: 'Platform',
    }[tier];
    const account = ['menu-profile', 'menu-privacy', 'menu-sign-out'];
    if (onPhone()) {
      await expect(page.getByTestId('side-nav')).toBeHidden();
      await page.getByTestId('open-menu').click();
      const menu = page.getByTestId('mobile-menu');
      await expect(menu.getByRole('navigation', { name: 'Main' })).toBeVisible();
      await expect(menu.getByTestId('scope-label-mobile')).toContainText(scope);
      for (const id of ['theme-toggle', ...account]) await expect(menu.getByTestId(id)).toBeVisible();
      await expectNoSeriousAxeIssues(page);
      await page.keyboard.press('Escape');
      await expect(menu).toBeHidden();
    } else {
      await expect(page.getByTestId('scope-label')).toContainText(scope);
      await expect(page.getByRole('banner').getByTestId('theme-toggle')).toBeVisible();
      await page.getByTestId('user-menu').click();
      for (const id of account) await expect(page.getByTestId(id)).toBeVisible();
      await page.keyboard.press('Escape');
      const nav = page.getByTestId('side-nav');
      const width = async () => (await nav.boundingBox())!.width;
      const wide = await width();
      await page.getByRole('button', { name: 'Collapse navigation' }).click();
      await expect.poll(width).toBeLessThan(wide);
      await page.getByRole('button', { name: 'Expand navigation' }).click();
      await expect.poll(width).toBe(wide);
    }
    for (const theme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: theme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      await expectNoSeriousAxeIssues(page);
    }

    const old = (await page.context().cookies()).find((c) => c.name === '__Host-rt')!;
    await signOut(page);
    // Put the old cookie back, as a thief would: it must be dead on the server, not just gone from the browser.
    await page.context().addCookies([old]);
    const refresh = page.waitForResponse((r) => r.url().endsWith('/auth/refresh'));
    await page.goto('/');
    expect((await refresh).status()).toBe(401);
    expect((await (await refresh).request().allHeaders()).cookie).toContain('__Host-rt=');
    await expect(page.getByRole('heading', { name: 'Sign in to Insure-IT' })).toBeVisible();
  });
}

test('AC-03-05: a wrong alias, email and password all look the same', async ({ page, user, request }) => {
  const person = user('wrongdoer');
  await new Api(request).enrol(person);
  await fromOwnAddress(page, 1);
  const seen: unknown[] = [];
  page.on('response', async (r) => {
    if (r.url().endsWith('/auth/sign-in'))
      seen.push([r.status(), ((await r.json()) as { code: string }).code]);
  });
  for (const change of [
    { alias: 'NOSUCH' },
    { email: `nobody@${person.email.split('@')[1]}` },
    { password: 'Wrong-Ledger-42' },
  ]) {
    await enterPassword(page, person, change);
    await expect(page.getByTestId('form-error')).toHaveText(REFUSED);
  }
  expect(seen).toEqual(Array(3).fill([401, 'invalid_credentials']));
});

test('AC-03-42: forgot password, reset once, and MFA is still asked', async ({ page, user, request }) => {
  const person = user('resetter');
  await new Api(request).enrol(person);
  await fromOwnAddress(page, 2);
  const ask = async (email: string) => {
    await page.goto('/forgot-password');
    await page.getByLabel('Company alias').fill(person.alias!);
    await page.getByLabel('Email').fill(email);
    await page.getByRole('button', { name: 'Send reset link' }).click();
    return page.getByTestId('forgot-sent').textContent();
  };
  const unknown = `nobody@${person.email.split('@')[1]}`;
  expect(await ask(unknown)).toBe(await ask(person.email));
  const mail = await waitForMail(person.email, /reset/i);
  expect(await mailsTo(unknown)).toEqual([]);

  const link = linkIn(mail, '/reset-password');
  const changed: Person = { ...person, password: 'Harvest-Anchor-58' };
  const setPassword = async (password: string) => {
    await page.goto('about:blank');
    await page.goto(link);
    await page.getByLabel('New password').fill(password);
    await page.getByLabel('Confirm password').fill(password);
    await page.getByRole('button', { name: 'Set password' }).click();
  };
  await setPassword(changed.password);
  await expect(page.getByRole('status').filter({ hasText: /./ })).toHaveText(
    'Password changed. Sign in with your new password.',
  );
  await setPassword('Another-Anchor-58');
  await expect(page.getByTestId('form-error')).toContainText('expired or was already used');

  await enterPassword(page, person);
  await expect(page.getByTestId('form-error')).toHaveText(REFUSED);
  await signIn(page, changed); // asks for the code, which signIn fills in
});

test('AC-04-02: dark is saved to the account and follows it to a new browser', async ({
  page,
  browser,
  user,
  request,
}, info) => {
  const person = user('themer');
  await new Api(request).enrol(person);
  await page.emulateMedia({ colorScheme: 'light' });
  await signIn(page, person);
  const saved = page.waitForResponse((r) => r.url().endsWith('/me/preferences') && r.ok());
  if (onPhone()) await page.getByTestId('open-menu').click();
  await page.getByRole('button', { name: 'Switch to dark mode' }).click();
  await saved;
  await page.reload();
  await signedIn(page);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  const other = await browser.newContext({ ...info.project.use, colorScheme: 'light' });
  const fresh = await other.newPage();
  await signIn(fresh, person);
  await expect(fresh.locator('html')).toHaveAttribute('data-theme', 'dark');
  await other.close();
});

test.describe('a paused company', () => {
  // Last on purpose: one file runs in order in one worker, and pausing blocks the whole company.
  test('AC-03-15, 17: pausing blocks sign-in with a clear reason, unpausing restores it', async ({
    page,
    tenant,
    request,
  }) => {
    const group = await new Api(request).signIn(tenant.groupAdmin);
    await group.post(`/companies/${tenant.companyId}/pause`, { reason: 'browser test' });
    try {
      await enterPassword(page, tenant.companyAdmin);
      await expect(page.getByTestId('form-error')).toHaveText(
        'Access for your company is paused. Contact your Group Admin.',
      );
    } finally {
      await group.post(`/companies/${tenant.companyId}/unpause`);
    }
    await signIn(page, tenant.companyAdmin);
  });
});
