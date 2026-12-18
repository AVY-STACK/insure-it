import { defineConfig, devices } from 'playwright/test';
import { API_PORT, LOCAL, ROOT, STATE, UI_ONLY, WEB_PORT } from './support/env';

/**
 * Two ways to run:
 *   ./run-local.sh [ui]        starts the app itself, no Docker (see that file)
 *   npx playwright test        against a stack that is already up (`make up`), as CI does
 */
const phone = devices['Pixel 7'];
const server = { reuseExistingServer: false, timeout: 120_000, stdout: 'ignore', stderr: 'pipe' } as const;

export default defineConfig({
  testDir: './specs',
  outputDir: `${STATE}/output`,
  forbidOnly: !!process.env.CI,
  retries: 0, // a flaky test is a defect, not something to hide
  workers: 4,
  timeout: 60_000,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: {
    baseURL: process.env.E2E_WEB_URL ?? `http://localhost:${WEB_PORT}`,
    locale: 'en-IN',
    timezoneId: 'Asia/Kolkata',
    // Traces and screenshots would hold test passwords and codes; they stay in the ignored output folder.
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'setup', testDir: './support', testMatch: 'world.setup.ts' },
    ...[
      { name: 'desktop', ip: '10.1.0.1', use: { viewport: { width: 1440, height: 900 } } },
      { name: 'phone', ip: '10.2.0.1', use: { ...phone, viewport: { width: 390, height: 844 } } },
    ].flatMap((size) => [
      { name: size.name, use: size.use, testIgnore: '**/*.live.spec.ts' },
      ...(UI_ONLY
        ? []
        : [
            {
              name: `${size.name}-live`,
              // Own address per project: failed sign-ins are rate limited per IP as well as per account.
              use: { ...size.use, extraHTTPHeaders: { 'X-Forwarded-For': size.ip } },
              testMatch: '**/*.live.spec.ts',
              dependencies: ['setup'],
            },
          ]),
    ]),
  ].filter((p) => !(UI_ONLY && p.name === 'setup')),
  webServer: LOCAL
    ? [
        {
          ...server,
          // A production build outside web/, so that first paint is tested as shipped.
          command: `npx vite build --outDir ${STATE}/web --emptyOutDir --logLevel error && npx vite preview --config ${ROOT}/tests/e2e/support/preview.config.mjs`,
          cwd: `${ROOT}/web`,
          url: `http://localhost:${WEB_PORT}`,
        },
        ...(UI_ONLY
          ? []
          : [
              {
                ...server,
                command: `.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port ${API_PORT} --no-access-log`,
                cwd: `${ROOT}/api`,
                url: `http://127.0.0.1:${API_PORT}/readyz`,
              },
            ]),
      ]
    : undefined,
});
