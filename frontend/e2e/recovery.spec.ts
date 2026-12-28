import { execSync } from 'node:child_process';
import { expect, test } from '@playwright/test';

/**
 * Backend kill/restart recovery (makeover Phase 2/5): start a Live run, restart
 * the backend container mid-gate, and verify — without reloading the page —
 * that the SSE stream reconnects (Last-Event-ID replay), the persisted gate
 * reappears, and approve → stored decision → checkpoint resume completes.
 *
 * Gated on E2E_RESTART_BACKEND=1 because it shells out to docker compose;
 * the CI e2e job sets it against the compose stack.
 */
test('live mode: backend restart recovers gate + resume without reload', async ({ page }) => {
  test.skip(!process.env.E2E_RESTART_BACKEND, 'requires E2E_RESTART_BACKEND=1 (docker compose stack)');
  const composeCmd = process.env.E2E_COMPOSE_CMD ?? 'docker compose -f ../docker-compose.yml restart backend';

  await page.goto('/?mode=live&autorun=0');
  await page.getByRole('button', { name: /Run workflow/ }).click();
  const dialog = page.getByRole('dialog', { name: 'Human approval gate' });
  await expect(dialog).toBeVisible({ timeout: 30_000 });

  execSync(composeCmd, { stdio: 'inherit', timeout: 120_000 });

  // Stream auto-reconnects; replayed approval_required re-presents the gate
  // with the same persisted token — no page reload happened.
  await expect(dialog).toBeVisible({ timeout: 60_000 });
  await dialog.getByRole('button', { name: /Approve & continue/ }).click();

  // Post-restart decisions are stored (no live runner) — resume replays checkpoints.
  const resume = page.getByRole('button', { name: /Resume from checkpoint/ });
  await expect(resume).toBeVisible({ timeout: 20_000 });
  await resume.click();
  await expect(page.getByText('6/6 steps completed')).toBeVisible({ timeout: 30_000 });
});
