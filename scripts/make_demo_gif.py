"""Record an animated Demo Mode run (incl. approval gate) as docs/assets/demo.gif.

Drives the real UI with Playwright: demo auto-runs (incl. the flaky-retry
path), pauses at the Risk Agent gate, the script approves, run completes.
Frames are downscaled and assembled with Pillow.

Usage:
    python scripts/make_demo_gif.py [--base-url http://localhost:5173]
Env: PLAYWRIGHT_CHROMIUM_PATH=/path/to/chromium (sandbox/CI without CDN).
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets" / "demo.gif"
FRAME_MS = 500
MAX_FRAMES = 26
WIDTH = 960


def main() -> int:
    parser = argparse.ArgumentParser(description="Record demo.gif from a live Demo Mode run.")
    parser.add_argument("--base-url", default=os.environ.get("DASHBOARD_URL", "http://localhost:5173"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed. Run: pip install playwright && playwright install chromium", file=sys.stderr)
        return 1
    try:
        from PIL import Image
    except ImportError:
        print("Pillow not installed. Run: pip install Pillow", file=sys.stderr)
        return 1

    launch_kwargs: dict = {"headless": True}
    chromium_path = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH")
    if chromium_path:
        launch_kwargs["executable_path"] = chromium_path
        launch_kwargs["args"] = ["--no-sandbox", "--disable-dev-shm-usage"]

    frames: list[Image.Image] = []
    approved = False
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
        page.goto(args.base_url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_selector("text=Research Agent", timeout=30_000)
        for _ in range(MAX_FRAMES):
            page.wait_for_timeout(FRAME_MS)
            raw = page.screenshot()
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            ratio = WIDTH / img.width
            frames.append(img.resize((WIDTH, int(img.height * ratio)), Image.LANCZOS))
            text = page.evaluate("document.body.innerText")
            if not approved and "Human-in-the-Loop Approval Gate" in text:
                # Hold on the settled dialog for ~1s so viewers can read the
                # gate payload before the script approves.
                page.wait_for_timeout(1_200)
                img = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
                ratio = WIDTH / img.width
                frames.append(img.resize((WIDTH, int(img.height * ratio)), Image.LANCZOS))
                page.get_by_role("dialog", name="Human approval gate") \
                    .get_by_role("button", name="Approve & continue").click()
                approved = True
            if approved and "6/6 steps completed" in text:
                page.wait_for_timeout(600)
                raw = page.screenshot()
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                ratio = WIDTH / img.width
                frames.append(img.resize((WIDTH, int(img.height * ratio)), Image.LANCZOS))
                break
        browser.close()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(OUT, save_all=True, append_images=frames[1:], duration=FRAME_MS, loop=0, optimize=True)
    print(f"Wrote {OUT} ({len(frames)} frames, {OUT.stat().st_size // 1024} KiB, approved={approved})")
    return 0 if approved else 1


if __name__ == "__main__":
    raise SystemExit(main())
