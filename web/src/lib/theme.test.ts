import { readFileSync } from 'node:fs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { readStoredPreference, resolveTheme, storePreference, THEME_STORAGE_KEY } from './theme';

describe('theme resolution', () => {
  it('follows the system only on "system"', () => {
    expect(resolveTheme('system', true)).toBe('dark');
    expect(resolveTheme('system', false)).toBe('light');
    expect(resolveTheme('light', true)).toBe('light');
    expect(resolveTheme('dark', false)).toBe('dark');
  });
  it('stores and reads the preference, ignoring junk', () => {
    expect(readStoredPreference()).toBe('system');
    storePreference('dark');
    expect(readStoredPreference()).toBe('dark');
    window.localStorage.setItem(THEME_STORAGE_KEY, 'purple');
    expect(readStoredPreference()).toBe('system');
  });
});

describe('theme-init.js (runs before first paint)', () => {
  const script = readFileSync('public/theme-init.js', 'utf8');
  const run = () => {
    // Runs the repo's own public/theme-init.js, exactly as the browser would.
    // eslint-disable-next-line @typescript-eslint/no-implied-eval, @typescript-eslint/no-unsafe-call
    new Function(script)();
  };
  const systemDark = (dark: boolean) => {
    vi.stubGlobal('matchMedia', () => ({ matches: dark }));
  };

  beforeEach(() => {
    document.documentElement.removeAttribute('data-theme');
  });

  it('applies a stored dark choice', () => {
    systemDark(false);
    window.localStorage.setItem(THEME_STORAGE_KEY, 'dark');
    run();
    expect(document.documentElement.dataset.theme).toBe('dark');
  });
  it('lets a stored light choice beat a dark system', () => {
    systemDark(true);
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light');
    run();
    expect(document.documentElement.dataset.theme).toBe('light');
  });
  it('follows the system when nothing is stored', () => {
    systemDark(true);
    run();
    expect(document.documentElement.dataset.theme).toBe('dark');
  });
  it('agrees with src/lib/theme.ts on the storage key', () => {
    expect(script).toContain(`'${THEME_STORAGE_KEY}'`);
  });
});

describe('index.html and the CSP', () => {
  const html = readFileSync('index.html', 'utf8');
  it('loads the theme script as an external, blocking script in <head>', () => {
    const head = html.slice(html.indexOf('<head>'), html.indexOf('</head>'));
    expect(head).toMatch(/<script src="\/theme-init\.js"><\/script>/);
    expect(head).not.toMatch(/<script[^>]*\b(defer|async|type="module")/);
  });
  it('has no inline script', () => {
    const inline = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)];
    expect(inline).toHaveLength(0);
  });
  it('makes no external requests', () => {
    expect(html).not.toMatch(/https?:\/\//);
  });
});
