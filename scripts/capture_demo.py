"""Capture crisp 1440x900 dark-mode screenshots with Playwright.

Produces:
  docs/assets/dashboard_overview.png  — full dashboard (DAG + KPI strip + trace table)
  docs/assets/trace_inspector.png     — paused human-in-the-loop approval gate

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


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture WarpSpeed dashboard screenshots (1440x900).")
    parser.add_argument("--base-url", default=os.environ.get("DASHBOARD_URL", "http://localhost:5173"))
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed. Run: pip install playwright && playwright install chromium", file=sys.stderr)
        return 1

    ASSETS.mkdir(parents=True, exist_ok=True)
    overview = ASSETS / "dashboard_overview.png"
    inspector = ASSETS / "trace_inspector.png"

    launch_kwargs: dict = {"headless": True}
    chromium_path = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH")
    if chromium_path:
        launch_kwargs["executable_path"] = chromium_path
    launch_kwargs["args"] = ["--no-sandbox", "--disable-dev-shm-usage"] if chromium_path else []

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)

        # 1) Overview: let the demo run progress (parallel fan-out visible)
        page.goto(args.base_url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_selector("text=Research Agent", timeout=30_000)
        page.wait_for_timeout(1700)  # ingest done, parallel audits running
        # Select Technical Audit node so inspector shows rich payload
        with contextlib.suppress(Exception):
            page.get_by_text("claude-sonnet", exact=False).first.click(timeout=3_000)
        page.wait_for_timeout(900)
        page.screenshot(path=str(overview))
        print(f"Wrote {overview}")

        # 2) Trace inspector + HITL gate: the demo auto-runs and pauses at the
        # Risk Agent gate. Wait on the dialog ROLE — a text search would match
        # the DAG footer ("…= human-in-the-loop approval gate") immediately.
        try:
            page.get_by_role("dialog", name="Human approval gate").wait_for(state="visible", timeout=20_000)
        except Exception:
            # Fallback: reload and wait again
            page.reload(wait_until="networkidle")
            page.get_by_role("dialog", name="Human approval gate").wait_for(state="visible", timeout=25_000)
        page.wait_for_timeout(600)
        page.screenshot(path=str(inspector))
        print(f"Wrote {inspector}")

        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
