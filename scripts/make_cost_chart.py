"""Render cost_waterfall.png from docs/assets/demo_run_summary.json.

The summary is a real completed API run (diligence-v1, auto_approve)
captured against the backend; per-step USD is recomputed with the same
DEFAULT_PRICES table the CostTracker uses (docs/COST_MODEL.md), so the
chart and the run's committed total agree.

Regenerate the summary first (backend on :8000):
    curl -s -X POST localhost:8000/v1/runs -H 'Content-Type: application/json' \\
      -d '{"workflow_id":"diligence-v1","auto_approve":true}'
    # poll GET /v1/runs/{id} until completed, then save {run_id,status,results,cost,steps}
Usage:  python scripts/make_cost_chart.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SUMMARY = ROOT / "docs" / "assets" / "demo_run_summary.json"
OUT = ROOT / "docs" / "assets" / "cost_waterfall.png"

BG = "#0D1117"
ACCENT = "#00D9FF"
TEXT = "#E6EDF3"
GRID = "#1E293B"


def main() -> int:
    import matplotlib
    from backend.engine.cost_tracker import DEFAULT_PRICES, PRICES_AS_OF

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    data = json.loads(SUMMARY.read_text())
    steps = data["steps"]
    # workflow order = topological level order recorded in the summary steps dict
    order = list(steps.keys())
    per_step = []
    for sid in order:
        priced = DEFAULT_PRICES.get(steps[sid]["model"], DEFAULT_PRICES["tool"])
        usd = (steps[sid]["approx_input_tokens"] / 1_000_000 * priced["input"]
               + steps[sid]["approx_output_tokens"] / 1_000_000 * priced["output"])
        per_step.append((sid, steps[sid]["agent"], usd))
    cumulative = []
    running = 0.0
    for _, _, usd in per_step:
        running += usd
        cumulative.append(running)
    committed = float(data["cost"]["committed_usd"])
    assert abs(committed - running) < 1e-4, f"chart total {running} != run committed {committed}"

    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=300)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    labels = [f"{sid}\n{agent}" for sid, agent, _ in per_step]
    bottoms = [0.0] + cumulative[:-1]
    bars = ax.bar(labels, [usd for _, _, usd in per_step], bottom=bottoms,
                 color=ACCENT, edgecolor=BG, width=0.62)
    for bar, (_, _, usd) in zip(bars, per_step, strict=True):
        ax.annotate(f"${usd:.4f}", (bar.get_x() + bar.get_width() / 2, bar.get_y() + bar.get_height()),
                    ha="center", va="bottom", fontsize=9, color=TEXT)
    ax.plot(range(len(per_step)), cumulative, color="#F97316", marker="o", linewidth=2,
            label="cumulative committed USD")
    for i, total in enumerate(cumulative):
        ax.annotate(f"${total:.3f}", (i, total), textcoords="offset points", xytext=(0, 10),
                    ha="center", fontsize=8, color="#F97316")
    ax.set_ylabel("USD (waterfall: step cost stacked to committed total)", color=TEXT)
    ax.set_title(f"WarpSpeed: per-step cost waterfall — diligence-v1 run {data['run_id'][:8]}\n"
                 f"committed ${committed:.5f} · prices as of {PRICES_AS_OF} (docs/COST_MODEL.md)",
                 color=TEXT, fontsize=12, loc="left")
    ax.tick_params(colors=TEXT)
    plt.setp(ax.get_xticklabels(), fontsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.legend(facecolor=BG, edgecolor=GRID, labelcolor=TEXT, loc="upper left")
    ax.set_ylim(0, max(cumulative) * 1.22)
    fig.text(0.01, 0.01,
             "Source: scripts/make_cost_chart.py — run summary in docs/assets/demo_run_summary.json",
             color=TEXT, fontsize=8, alpha=0.7)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(OUT, facecolor=BG)
    plt.close(fig)
    print(f"Wrote {OUT} (committed ${committed:.5f} across {len(per_step)} steps)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
