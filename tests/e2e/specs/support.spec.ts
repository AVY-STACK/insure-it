/** Self-tests of the helpers, so that a pass elsewhere means something. No app needed. */
import { expect, test } from 'playwright/test';
import { scan } from '../support/axe';
import { base32Decode, totpAt } from '../support/totp';

const SIZES: Record<string, { width: number; height: number }> = {
  desktop: { width: 1440, height: 900 },
  phone: { width: 390, height: 844 },
};

test('each project runs at the size section 14 asks for', ({ page }, info) => {
  expect(page.viewportSize()).toEqual(SIZES[info.project.name]);
});

test('TOTP matches the RFC 6238 test values', () => {
  const secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'; // "12345678901234567890"
  expect(base32Decode(secret).toString()).toBe('12345678901234567890');
  for (const [seconds, code] of [
    [59, '287082'],
    [1111111109, '081804'],
    [1234567890, '005924'],
    [2000000000, '279037'],
    [20000000000, '353130'],
  ] as const) {
    expect(totpAt(secret, Math.floor(seconds / 30))).toBe(code);
  }
});

test('the axe check finds a known fault and accepts a sound page', async ({ page }) => {
  const impacts = async (body: string) => {
    await page.setContent(`<html lang="en"><title>t</title><main><h1>x</h1>${body}</main></html>`);
    return (await scan(page)).violations.map((v) => `${v.impact} ${v.id}`);
  };
  expect(await impacts('<input type="text">')).toContain('critical label');
  expect(await impacts('<p style="color:#ccc;background:#fff">pale</p>')).toContain('serious color-contrast');
  expect(await impacts('<label>Name <input type="text"></label>')).toEqual([]);
});
