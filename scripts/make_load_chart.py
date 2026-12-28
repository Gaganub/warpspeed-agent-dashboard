"""Render latency_percentiles.png from benchmarks/load_results.json.

Reads the raw per-run latencies committed by scripts/load_test.py and draws
grouped p50/p95/p99 bars per concurrency level. Unified theme with the
benchmark chart (#0D1117 bg, #00D9FF accent), 300 DPI.

Usage:  python scripts/make_load_chart.py [--from-json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "benchmarks" / "load_results.json"
OUT = ROOT / "docs" / "assets" / "latency_percentiles.png"

BG = "#0D1117"
ACCENT = "#00D9FF"
NAVY = "#163A5F"
TEXT = "#E6EDF3"
GRID = "#1E293B"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = json.loads(RESULTS.read_text())["levels"]
    labels = [f"{r['concurrency']} concurrent" for r in rows]
    p50 = [r["latency_ms"]["p50"] for r in rows]
    p95 = [r["latency_ms"]["p95"] for r in rows]
    p99 = [r["latency_ms"]["p99"] for r in rows]

    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=300)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    x = range(len(rows))
    width = 0.26
    bars1 = ax.bar([i - width for i in x], p50, width, color=ACCENT, label="p50")
    bars2 = ax.bar(list(x), p95, width, color="#38BDF8", label="p95")
    bars3 = ax.bar([i + width for i in x], p99, width, color="#F97316", label="p99")
    for bars in (bars1, bars2, bars3):
        for bar in bars:
            ax.annotate(f"{bar.get_height():.0f}",
                        (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                        ha="center", va="bottom", fontsize=8, color=TEXT)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, color=TEXT)
    ax.set_ylabel("run completion latency (ms, create→completed)", color=TEXT)
    ax.set_title("WarpSpeed: run-completion latency percentiles under load\n"
                 "support-triage-v1 via HTTP API (50-run batches at max concurrency)",
                 color=TEXT, fontsize=12, loc="left")
    ax.tick_params(colors=TEXT)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.legend(facecolor=BG, edgecolor=GRID, labelcolor=TEXT, loc="upper left")
    ymax = max(p99) * 1.18
    ax.set_ylim(0, ymax)
    fig.text(0.01, 0.01,
             "Source: scripts/load_test.py — raw trials in benchmarks/load_results.json",
             color=TEXT, fontsize=8, alpha=0.7)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, facecolor=BG)
    plt.close(fig)
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
