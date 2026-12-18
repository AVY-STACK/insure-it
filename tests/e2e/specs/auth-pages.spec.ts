/** Sign-in, MFA, forgot/reset and invite pages with a mocked API. The real API: auth.live.spec.ts. */
import fs from 'node:fs';
import { expect, test, type Page } from 'playwright/test';
import { expectNoSeriousAxeIssues } from '../support/axe';
import { ROOT } from '../support/env';
import { mockApi, problem } from '../support/mockApi';

const SECRET = 'JBSWY3DPEHPK3PXP';
const PASSWORD = 'Monsoon-Ledger-42';
const codes = Array.from({ length: 10 }, (_, i) => `ABCD-EFGH-JKLM-NP${String(i).padStart(2, '0')}`);
const toMfaSetup = {
  'POST /auth/sign-in': { json: { next: 'mfa_setup', challenge_token: 'step-one' } },
  'POST /auth/mfa/setup': {
    json: { secret: SECRET, otpauth_uri: `otpauth://totp/Insure-IT:a?secret=${SECRET}` },
  },
  'POST /auth/mfa/setup/confirm': { json: { access_token: 'access', recovery_codes: codes } },
};
const toTotp = { 'POST /auth/sign-in': { json: { next: 'totp', challenge_token: 'step-one' } } };
const invite = {
  'POST /auth/invite/info': { json: { email: 'asha@company.test', scope_name: 'Company A' } },
};

async function submitSignIn(page: Page): Promise<void> {
  await page.getByLabel('Company alias').fill('DEMOA');
  await page.getByLabel('Email').fill('asha@company.test');
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
}
const heading = (page: Page, name: string) => expect(page.getByRole('heading', { name })).toBeVisible();

/** Every state a person can meet on these pages, and how to reach it. */
const states: { name: string; open: (page: Page) => Promise<void> }[] = [
  {
    name: 'sign-in',
    open: async (page) => {
      await mockApi(page);
      await page.goto('/sign-in');
      await heading(page, 'Sign in to Insure-IT');
    },
  },
  {
    name: 'sign-in with field errors',
    open: async (page) => {
      await mockApi(page);
      await page.goto('/sign-in');
      await page.getByRole('button', { name: 'Sign in' }).click();
      await expect(page.getByText('Enter your company alias.')).toBeVisible();
    },
  },
  {
    name: 'sign-in refused',
    open: async (page) => {
      await mockApi(page, { 'POST /auth/sign-in': problem(401, 'invalid_credentials') });
      await page.goto('/sign-in');
      await submitSignIn(page);
      await expect(page.getByRole('alert')).toHaveText('Sign-in details are not correct.');
    },
  },
  {
    name: 'authenticator code',
    open: async (page) => {
      await mockApi(page, toTotp);
      await page.goto('/sign-in');
      await submitSignIn(page);
      await heading(page, 'Enter your code');
    },
  },
  {
    name: 'recovery code',
    open: async (page) => {
      await mockApi(page, toTotp);
      await page.goto('/sign-in');
      await submitSignIn(page);
      await page.getByRole('button', { name: 'Use a recovery code' }).click();
      await heading(page, 'Enter a recovery code');
    },
  },
  {
    name: 'MFA set-up',
    open: async (page) => {
      await mockApi(page, toMfaSetup);
      await page.goto('/sign-in');
      await submitSignIn(page);
      await expect(page.getByAltText('QR code for your authenticator app')).toBeVisible();
      await page.getByText('Cannot scan it?').click();
      await expect(page.getByTestId('mfa-secret')).toHaveText(SECRET);
    },
  },
  {
    name: 'MFA recovery codes',
    open: async (page) => {
      await mockApi(page, toMfaSetup);
      await page.goto('/sign-in');
      await submitSignIn(page);
      await page.getByLabel('6-digit code').fill('123456');
      await page.getByRole('button', { name: 'Verify' }).click();
      await heading(page, 'Save your recovery codes');
    },
  },
  {
    name: 'MFA finished',
    open: async (page) => {
      await states.find((s) => s.name === 'MFA recovery codes')!.open(page);
      await page.getByLabel('I have saved my recovery codes').check();
      await page.getByRole('button', { name: 'Finish' }).click();
      await heading(page, 'You are all set.');
    },
  },
  {
    name: 'forgot password',
    open: async (page) => {
      await mockApi(page);
      await page.goto('/forgot-password');
      await heading(page, 'Reset your password');
    },
  },
  {
    name: 'forgot password sent',
    open: async (page) => {
      await mockApi(page, { 'POST /auth/password/forgot': { status: 202, json: { status: 'accepted' } } });
      await page.goto('/forgot-password');
      await page.getByLabel('Company alias').fill('DEMOA');
      await page.getByLabel('Email').fill('asha@company.test');
      await page.getByRole('button', { name: 'Send reset link' }).click();
      await expect(page.getByTestId('forgot-sent')).toBeVisible();
    },
  },
  {
    name: 'reset password',
    open: async (page) => {
      await mockApi(page);
      await page.goto('/reset-password#t=reset-token');
      await expect(page.getByTestId('password-rules')).toBeVisible();
    },
  },
  {
    name: 'reset password with mismatch',
    open: async (page) => {
      await mockApi(page);
      await page.goto('/reset-password#t=reset-token');
      await page.getByLabel('New password').fill(PASSWORD);
      await page.getByLabel('Confirm password').fill('something else');
      await page.getByRole('button', { name: 'Set password' }).click();
      await expect(page.getByText('The passwords do not match.')).toBeVisible();
    },
  },
  {
    name: 'reset link dead',
    open: async (page) => {
      await mockApi(page);
      await page.goto('/reset-password');
      await expect(page.getByTestId('reset-expired')).toBeVisible();
    },
  },
  {
    name: 'invite',
    open: async (page) => {
      await mockApi(page, invite);
      await page.goto('/accept-invite#t=invite-token');
      await expect(page.getByTestId('invite-info')).toContainText('Company A');
    },
  },
  {
    name: 'invite dead',
    open: async (page) => {
      await mockApi(page, { 'POST /auth/invite/info': problem(410, 'link_invalid') });
      await page.goto('/accept-invite#t=invite-token');
      await expect(page.getByTestId('invite-dead')).toBeVisible();
    },
  },
];

for (const state of states) {
  for (const theme of ['light', 'dark'] as const) {
    test(`AC-04-14 axe: ${state.name}, ${theme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme });
      await state.open(page);
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      await expectNoSeriousAxeIssues(page);
    });
  }

  test(`AC-04-12 touch targets and no sideways scroll: ${state.name}`, async ({ page }, info) => {
    test.skip(info.project.name !== 'phone', 'the 44 px rule is for phones');
    await state.open(page);
    const small = await page.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>('a[href],button,input,select,summary,textarea')]
        .filter((el) => el.checkVisibility())
        .map((el) => {
          // A tick box may be small when its label is the target.
          const target =
            el instanceof HTMLInputElement && el.type === 'checkbox' ? (el.closest('label') ?? el) : el;
          const { width, height } = target.getBoundingClientRect();
          return { what: el.getAttribute('aria-label') ?? el.textContent ?? el.tagName, width, height };
        })
        .filter((t) => t.width < 44 || t.height < 44),
    );
    expect.soft(small).toEqual([]);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test.describe('sign-in page', () => {
  test.beforeEach(async ({ page }) => {
    await states[0]!.open(page);
  });

  test('AC-03-01 opens on Company with alias, email and password', async ({ page }) => {
    const tier = page.getByLabel('Sign in as');
    await expect(tier).toHaveValue('company');
    await expect(tier.locator('option')).toHaveText(['Company', 'Group', 'Platform']);
    for (const label of ['Company alias', 'Email']) await expect(page.getByLabel(label)).toBeVisible();
    await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'password');
    // The mark is decorative (empty alt) beside the name as text; check that the file really loads.
    await expect(page.getByRole('main').getByText('Insure-IT', { exact: true })).toBeVisible();
    const mark = page.getByRole('main').locator('img[src$="insureit-mark.svg"]');
    expect(await mark.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  });

  test('AC-03-02 Group and Platform change the fields', async ({ page }) => {
    const tier = page.getByLabel('Sign in as');
    await tier.selectOption('group');
    await expect(page.getByLabel('Group alias')).toBeVisible();
    await expect(page.getByLabel('Company alias')).toHaveCount(0);
    await tier.selectOption('platform');
    await expect(page.getByTestId('sign-in-form').locator('input')).toHaveCount(2);
    await expect(page.getByLabel('Email')).toBeVisible();
    await expect(page.getByLabel('Password', { exact: true })).toBeVisible();
  });

  test('AC-03-03 the alias turns to capitals while typing', async ({ page }) => {
    const alias = page.getByLabel('Company alias');
    await alias.pressSequentially('demoa');
    await expect(alias).toHaveValue('DEMOA');
    await alias.fill('');
    await alias.pressSequentially('ab-c 1efghijklm');
    await expect(alias).toHaveValue('ABC1EFGHIJ');
  });

  test('AC-03-04 the eye button shows and hides the password', async ({ page }) => {
    const password = page.getByLabel('Password', { exact: true });
    await password.fill(PASSWORD);
    await page.getByRole('button', { name: 'Show password' }).click();
    await expect(password).toHaveAttribute('type', 'text');
    await expect(password).toHaveValue(PASSWORD);
    const hide = page.getByRole('button', { name: 'Hide password' });
    await expect(hide).toHaveAttribute('aria-pressed', 'true');
    await hide.click();
    await expect(password).toHaveAttribute('type', 'password');
    await expect(page.getByRole('button', { name: 'Show password' })).toHaveAttribute(
      'aria-pressed',
      'false',
    );
  });

  test('AC-04-11 works by keyboard alone, with visible focus', async ({ page }) => {
    await page.getByLabel('Sign in as').focus();
    const order: string[] = [];
    for (let i = 0; i < 6; i++) {
      const focused = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement;
        const style = getComputedStyle(el);
        const ring =
          (style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) || style.boxShadow !== 'none';
        return { id: el.dataset.testid ?? el.tagName, ring };
      });
      order.push(focused.id);
      expect(focused.ring, `visible focus on ${focused.id}`).toBe(true);
      await page.keyboard.press('Tab');
    }
    expect(order).toEqual([
      'tier-select',
      'alias-input',
      'email-input',
      'password-input',
      'password-toggle',
      'sign-in-submit',
    ]);
  });
});

test('AC-04-01 the theme follows the device until the person chooses', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await states[0]!.open(page);
  const html = page.locator('html');
  await expect(html).toHaveAttribute('data-theme', 'dark');
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(html).toHaveAttribute('data-theme', 'light');
  await page.getByRole('button', { name: 'Switch to dark mode' }).click();
  await expect(html).toHaveAttribute('data-theme', 'dark');
});

test('AC-04-02 (browser part) a saved dark choice is there at the first paint', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await states[0]!.open(page);
  await page.getByRole('button', { name: 'Switch to dark mode' }).click();
  // Samples the background of every frame from the first one that has a body.
  await page.addInitScript(() => {
    const seen: string[] = ((window as unknown as { seen: string[] }).seen = []);
    const sample = () => {
      if (document.body) {
        seen.push(
          `${document.documentElement.dataset.theme} ${getComputedStyle(document.body).backgroundColor}`,
        );
      }
      if (seen.length < 30) requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  });
  await page.reload();
  await heading(page, 'Sign in to Insure-IT');
  await page.waitForFunction(() => (window as unknown as { seen: string[] }).seen.length >= 30);
  const seen = await page.evaluate(() => [...new Set((window as unknown as { seen: string[] }).seen)]);
  expect(seen).toEqual(['dark rgb(18, 24, 31)']); // #12181F, section 11
});

test('AC-04-13 nothing animates with reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await states[0]!.open(page);
  const moving = await page.evaluate(
    () =>
      [...document.querySelectorAll('*')].filter((el) => {
        const s = getComputedStyle(el);
        const longest = (v: string) => Math.max(...v.split(',').map(parseFloat));
        return (
          longest(s.transitionDuration) > 0.01 ||
          (s.animationName !== 'none' && longest(s.animationDuration) > 0.01)
        );
      }).length,
  );
  expect(moving).toBe(0);
});

test('AC-04-20 only our own host is asked, and the production CSP blocks nothing', async ({
  page,
  baseURL,
}) => {
  // The preview server sends no CSP, so the one from the production image is added to the page.
  const nginx = fs.readFileSync(`${ROOT}/infra/docker/nginx.conf`, 'utf8');
  const csp = /Content-Security-Policy "([^"]+)"/.exec(nginx)?.[1];
  expect(csp).toBeTruthy();
  expect(csp).not.toContain('unsafe-inline');
  const blocked: string[] = [];
  const hosts = new Set<string>();
  page.on('request', (r) => {
    if (!r.url().startsWith('data:')) hosts.add(new URL(r.url()).origin);
  });
  page.on('console', (m) => {
    if (m.text().includes('Content Security Policy')) blocked.push(m.text());
  });
  await page.route('**/sign-in', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': csp! } });
  });
  await states.find((s) => s.name === 'MFA set-up')!.open(page); // has the QR image, which is a data: URL
  expect(blocked).toEqual([]);
  expect([...hosts]).toEqual([baseURL]);
});

test('AC-04-18 (part) errors sit beside their fields and nothing is sent', async ({ page }) => {
  const calls = await mockApi(page);
  await page.goto('/sign-in');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByLabel('Company alias')).toHaveAccessibleDescription('Enter your company alias.');
  await expect(page.getByLabel('Email')).toHaveAccessibleDescription('Enter your email.');
  await expect(page.getByLabel('Password', { exact: true })).toHaveAccessibleDescription(
    'Enter your password.',
  );
  expect(calls.map((c) => c.key)).not.toContain('POST /auth/sign-in');
});

test('a failed submit moves focus to the first invalid field (docs/design/components.md)', async ({
  page,
}) => {
  await states.find((s) => s.name === 'sign-in with field errors')!.open(page);
  await expect(page.getByLabel('Company alias')).toBeFocused();
});

for (const [link, api] of [
  ['/accept-invite', invite],
  ['/reset-password', {}],
] as const) {
  test(`${link}: the token leaves the address bar and never reaches storage`, async ({ page }) => {
    const urls: string[] = [];
    page.on('request', (r) => urls.push(r.url()));
    await mockApi(page, api);
    await page.goto(`${link}#t=very-secret-token`);
    await expect(page.getByTestId('new-password-form')).toBeVisible();
    expect(page.url()).not.toContain('very-secret-token');
    const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]));
    expect(stored).not.toContain('very-secret-token');
    expect(urls.slice(1).join()).not.toContain('very-secret-token');
  });
}

test('a rate-limited sign-in says how long to wait', async ({ page }) => {
  await mockApi(page, { 'POST /auth/sign-in': problem(429, 'rate_limited', { 'retry-after': '120' }) });
  await page.goto('/sign-in');
  await submitSignIn(page);
  await expect(page.getByRole('alert')).toHaveText('Too many attempts. Try again in 2 minutes.');
});
