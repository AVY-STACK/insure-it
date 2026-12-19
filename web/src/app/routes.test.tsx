import { describe, expect, it } from 'vitest';
import {
  accountRoutes,
  companyRoutes,
  groupExtraRoutes,
  groupRoutes,
  platformRoutes,
  publicRoutes,
  signedInRoutes,
} from './routes';

const all = [...publicRoutes, ...signedInRoutes];

describe('route table (spec section 12)', () => {
  it('has unique ids and paths', () => {
    expect(new Set(all.map((r) => r.id)).size).toBe(all.length);
    expect(new Set(all.map((r) => r.path)).size).toBe(all.length);
  });

  it('covers every public screen', () => {
    const titles = publicRoutes.map((r) => r.title);
    expect(titles).toEqual(
      expect.arrayContaining([
        'Sign in',
        'Set up two-step sign-in',
        'Reset your password',
        'Welcome to Insure-IT',
        'Secure link',
        'Surveyor upload',
      ]),
    );
  });

  it('covers every company screen', () => {
    const ids = companyRoutes.map((r) => r.id);
    for (const id of [
      'C1',
      'C2',
      'C3',
      'C5',
      'C6',
      'C7',
      'C8',
      'C9',
      'C10',
      'C11',
      'C12',
      'C13a',
      'C13b',
      'C13c',
      'C13d',
      'C13e',
      'C13f',
      'C14a',
      'C14b',
      'C17',
    ]) {
      expect(ids).toContain(id);
    }
    expect(companyRoutes.some((r) => r.title === 'Add policy')).toBe(true);
    expect(companyRoutes.some((r) => r.title === 'Edit policy')).toBe(true);
    expect(accountRoutes.map((r) => r.id)).toEqual(['C15', 'C16']);
  });

  it('covers the group screens and all twelve platform screens', () => {
    expect(groupRoutes.map((r) => r.id)).toEqual(['G1', 'G2', 'G3']);
    expect(groupExtraRoutes.map((r) => r.id)).toEqual(['G1b', 'G2b', 'G3a', 'G3b']);
    expect(platformRoutes.map((r) => r.id)).toEqual([
      'A1',
      'A2',
      'A3',
      'A4',
      'A5',
      'A6',
      'A7',
      'A8',
      'A9',
      'A10',
      'A11',
      'A12',
    ]);
  });

  it('keeps tiers apart by path prefix', () => {
    expect(groupRoutes.every((r) => r.path.startsWith('/group'))).toBe(true);
    expect(platformRoutes.every((r) => r.path.startsWith('/platform'))).toBe(true);
  });

  it('marks only screens that have a page as built, and keeps the rest honest', () => {
    const built = all.filter((r) => r.built).map((r) => r.id);
    expect(built.slice(0, 5)).toEqual(['P1', 'P2', 'P3a', 'P3b', 'P4']);
    expect(built).toContain('C13a');
    expect(built).toContain('A12');
    expect(all.find((r) => r.id === 'C1')?.built).toBeFalsy();
    expect(all.find((r) => r.id === 'A5')?.built).toBeFalsy();
  });
});
