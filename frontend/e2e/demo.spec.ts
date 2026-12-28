import { expect, test } from '@playwright/test';

/** Demo Mode end-to-end (Phase 4): load → watch run stream (incl. flaky retry)
 *  → approval gate pauses → approve → run completes. No backend needed. */
test('demo mode: streams, retries, gates, approves, completes', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /WarpSpeed/ })).toBeVisible();
  await expect(page.getByText('Research Agent').first()).toBeVisible();

  // the adversarial demo path: Tech Audit fails attempt 1 (simulated 503), retries
  await expect(page.getByText(/technical retry/).first()).toBeVisible({ timeout: 20_000 });

  // human-in-the-loop gate pauses the run
  const dialog = page.getByRole('dialog', { name: 'Human approval gate' });
  await expect(dialog).toBeVisible({ timeout: 30_000 });
  await expect(dialog.getByText('Risk Agent').first()).toBeVisible();

  await dialog.getByRole('button', { name: /Approve & continue/ }).click();

  // run completes: KPI strip shows completed + all 6 steps
  await expect(page.getByText('6/6 steps completed')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/all steps completed/)).toBeVisible({ timeout: 10_000 });
});

test('demo mode: rejecting the gate skips downstream safely', async ({ page }) => {
  await page.goto('/?workflow=support-triage-v1');
  const dialog = page.getByRole('dialog', { name: 'Human approval gate' });
  await expect(dialog).toBeVisible({ timeout: 30_000 });
  await dialog.getByRole('button', { name: /Reject step/ }).click();
  await page
    .getByText(/gate rejected/)
    .first()
    .waitFor({ timeout: 15_000 });
});

test('command palette: Cmd-K opens, filters scenarios, closes on Escape', async ({ page }) => {
  await page.goto('/?autorun=0');
  await page.keyboard.press('Control+k');
  const palette = page.getByRole('dialog', { name: 'Command palette' });
  await expect(palette).toBeVisible();
  await palette.getByLabel('Command search').fill('Incident');
  await expect(palette.getByText(/Run scenario: Incident Response/)).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(palette).toBeHidden();
});
