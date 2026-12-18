import fs from 'node:fs';
import type { AxeResults } from 'axe-core';
import { expect, type Page } from 'playwright/test';

const source = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8');

/** Section 14: zero serious or critical issues. Nothing is excluded or disabled here, on purpose. */
export async function expectNoSeriousAxeIssues(page: Page): Promise<void> {
  const results = await scan(page);
  const bad = results.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map(
      (v) =>
        `${v.impact} ${v.id}: ${v.nodes.map((n) => `${n.target.join(' ')} (${n.failureSummary ?? ''})`).join(' | ')}`,
    );
  expect(bad, 'serious or critical axe issues').toEqual([]);
  // An empty page has no violations either, so make sure that rules really ran.
  expect(results.passes.length, 'axe rules that ran and passed').toBeGreaterThan(5);
}

export async function scan(page: Page): Promise<AxeResults> {
  // evaluate, not a script tag: the app's CSP would rightly block that.
  await page.evaluate(source);
  return page.evaluate(() => (window as unknown as { axe: { run: () => Promise<AxeResults> } }).axe.run());
}
