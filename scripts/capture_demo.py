"""Capture crisp 1440x900 screenshots in BOTH themes with Playwright.

Produces (device_scale_factor=2, i.e. 2880x1800 px):
  docs/assets/dashboard_overview.png          — dark, DAG + KPI strip + trace
  docs/assets/dashboard_overview_light.png    — light theme, same moment
  docs/assets/trace_inspector.png             — dark, HITL approval gate paused
  docs/assets/trace_inspector_light.png       — light theme, same gate

The demo auto-runs on load: ingest completes, then the three parallel audit
steps run. We click the `technical` DAG node (data-step-id) so the inspector
shows a rich payload, screenshot the overview, then wait for the Risk Agent
approval gate dialog (by role) for the inspector shots.

Prerequisites:
    pip install playwright
    playwright install chromium        (or set PLAYWRIGHT_CHROMIUM_PATH)

Usage:
    python scripts/capture_demo.py [--base-url http://localhost:5173]
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"


def capture_theme(page, theme: str, base_url: str) -> tuple[Path, Path]:
    suffix = "" if theme == "dark" else "_light"
    overview = ASSETS / f"dashboard_overview{suffix}.png"
    inspector = ASSETS / f"trace_inspector{suffix}.png"

    page.goto(base_url, wait_until="domcontentloaded", timeout=60_000)
    page.evaluate(
        "(t) => { try { localStorage.setItem('ws-theme', t); } catch (e) {} }", theme)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("text=Research Agent", timeout=30_000)
    # Select the Technical Audit node so the inspector shows a rich payload.
    # force=True: a plain click waits for the pulsing running node to become
    # "stable", by which time the Risk gate has already opened (demo steps
    # run at latency/1.6, so the gate lands ~3.4s after load).
    with contextlib.suppress(Exception):
        page.locator('[data-step-id="technical"]').first.click(timeout=3_000, force=True)
    # Ingest done + parallel audits in flight = the money shot; the gate
    # cannot appear for another ~2s after this trace line.
    with contextlib.suppress(Exception):
        page.get_by_text("ingest completed").wait_for(state="visible", timeout=10_000)
    page.wait_for_timeout(250)
    page.screenshot(path=str(overview))
    print(f"Wrote {overview}")

    # HITL gate: the demo pauses at the Risk Agent gate. Wait on the dialog
    # ROLE — a text search would match the DAG footer immediately.
    try:
        page.get_by_role("dialog", name="Human approval gate").wait_for(state="visible", timeout=20_000)
    except Exception:
        page.reload(wait_until="domcontentloaded")
        page.get_by_role("dialog", name="Human approval gate").wait_for(state="visible", timeout=25_000)
    page.wait_for_timeout(600)
    page.screenshot(path=str(inspector))
    print(f"Wrote {inspector}")
    return overview, inspector


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture WarpSpeed dashboard screenshots (1440x900 @2x, both themes).")
    parser.add_argument("--base-url", default=os.environ.get("DASHBOARD_URL", "http://localhost:5173"))
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed. Run: pip install playwright && playwright install chromium", file=sys.stderr)
        return 1

    ASSETS.mkdir(parents=True, exist_ok=True)

    launch_kwargs: dict = {"headless": True}
    chromium_path = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH")
    if chromium_path:
        launch_kwargs["executable_path"] = chromium_path
        launch_kwargs["args"] = ["--no-sandbox", "--disable-dev-shm-usage"]

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        for theme in ("dark", "light"):
            page = browser.new_page(
                viewport={"width": 1440, "height": 900}, device_scale_factor=2)
            capture_theme(page, theme, args.base_url)
            page.close()
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
