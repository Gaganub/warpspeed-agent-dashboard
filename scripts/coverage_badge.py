"""Generate docs/assets/coverage.svg from coverage.json (pytest --cov-report=json).

Usage: python scripts/coverage_badge.py [coverage.json] [out.svg]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "coverage.json"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "assets" / "coverage.svg"
    data = json.loads(src.read_text())
    pct = float(data["totals"]["percent_covered"])
    label, value = "coverage", f"{pct:.0f}%"
    color = "#4ADE80" if pct >= 90 else "#F59E0B" if pct >= 75 else "#EF4444"
    w1, w2 = 8 + 6 * len(label), 8 + 7 * len(value)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w1 + w2}" height="20" role="img" aria-label="coverage {value}">
  <rect width="{w1}" height="20" fill="#0D1117"/><rect x="{w1}" width="{w2}" height="20" fill="{color}"/>
  <text x="{w1 // 2}" y="14" fill="#E6EDF3" font-family="Verdana,sans-serif" font-size="11" text-anchor="middle">{label}</text>
  <text x="{w1 + w2 // 2}" y="14" fill="#0D1117" font-family="Verdana,sans-serif" font-size="11" font-weight="bold" text-anchor="middle">{value}</text>
</svg>
"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg)
    print(f"Wrote {out} ({value})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
