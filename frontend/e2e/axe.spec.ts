import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

/** Accessibility scan (Phase 4): no serious/critical axe violations. */
test('axe: no serious or critical violations on the dashboard', async ({ page }) => {
  await page.goto('/');
  await page.waitForTimeout(1500);
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
  expect(
    blocking.map((v) => `${v.id}: ${v.help}`),
    `serious/critical violations: ${JSON.stringify(blocking.map((v) => v.id))}`,
  ).toEqual([]);
});
