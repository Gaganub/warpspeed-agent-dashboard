"""Benchmark: sequential vs topological-parallel DAG execution — measured, repeated.

Design (Phase 5 rigor):
* **N≥30 trials** per configuration (default; `--trials` overrides for CI speed),
  report **median + IQR** — never a single run.
* Both modes run the *same* DAGRunner + sleeping step fns: sequential =
  `max_workers=1`, parallel = `max_workers=8`. Nothing is analytically faked.
* **Critical-path (Amdahl) ceiling** plotted per config: speedup cannot exceed
  sequential_total / critical_path, which is why the curve plateaus as fan-out
  grows — the chart shows the bound, not just the bars.
* Fan-out widths: 3 / 5 / 8 / 12-step workflows (1 ingest → N audits → 1 join).

Outputs (committed, regenerable):
  docs/assets/dag_parallel_speedup.png        300-DPI dark-theme chart
  docs/assets/dag_benchmark_results.json      raw trials + medians/IQR
  docs/assets/benchmark_threshold.json        CI regression threshold

Usage:
  python scripts/benchmark_dag.py                 # 30 trials (local, committed results)
  python scripts/benchmark_dag.py --trials 7 --check   # CI guard: threshold only
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.engine.dag_runner import DAGNode, DAGRunner  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
BENCH_DIR = ROOT / "benchmarks"
THEME = {"bg": "#0D1117", "parallel": "#00D9FF", "sequential": "#163A5F", "text": "#E6EDF3"}

CONFIGS: list[tuple[str, int]] = [("3-step", 1), ("5-step", 3), ("8-step", 6), ("12-step (wide)", 10)]


def make_workflow(audit_count: int) -> list[DAGNode]:
    nodes = [DAGNode(id="ingest", agent="Ingest", task="ingest", latency_ms=60,
                     approx_input_tokens=8000, approx_output_tokens=1000)]
    audits = [DAGNode(id=f"audit_{i}", agent=f"Audit {i + 1}", task=f"audit {i + 1}",
                      depends_on=["ingest"], latency_ms=80 + i * 12,
                      approx_input_tokens=3000, approx_output_tokens=1500)
              for i in range(audit_count)]
    nodes += audits
    nodes.append(DAGNode(id="join", agent="Synthesis", task="join",
                         depends_on=[a.id for a in audits], latency_ms=60,
                         approx_input_tokens=4000, approx_output_tokens=2000))
    return nodes


def simulated_step(node: DAGNode, upstream: dict) -> dict:
    time.sleep(node.latency_ms / 1000.0)
    return {"ok": node.id}


async def time_mode(nodes: list[DAGNode], max_workers: int) -> float:
    runner = DAGRunner(nodes, step_fn=simulated_step, retry_delay_s=0.001, max_workers=max_workers)
    started = time.perf_counter()
    await runner.run()
    return (time.perf_counter() - started) * 1000


def stats(values: list[float]) -> dict:
    q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {"n": len(values), "median_ms": round(median, 1), "q1_ms": round(q1, 1),
            "q3_ms": round(q3, 1), "iqr_ms": round(q3 - q1, 1),
            "min_ms": round(min(values), 1), "max_ms": round(max(values), 1)}


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--check", action="store_true", help="assert median speedup ≥ committed threshold; no chart write")
    parser.add_argument("--from-json", action="store_true", help="redraw chart from committed dag_benchmark_results.json (no re-benchmark)")
    parser.add_argument("--min-speedup", type=float, default=None, help="override threshold (default: threshold file)")
    args = parser.parse_args()

    if args.from_json:
        payload = json.loads((ASSETS / "dag_benchmark_results.json").read_text())
        write_chart(payload["configurations"])
        print("Redrew chart from committed results JSON")
        return 0
    threshold_path = ASSETS / "benchmark_threshold.json"
    threshold = json.loads(threshold_path.read_text()) if threshold_path.exists() else {"min_median_speedup_widest": 1.5}
    min_speedup = args.min_speedup if args.min_speedup is not None else float(threshold["min_median_speedup_widest"])

    results: list[dict] = []
    for label, audits in CONFIGS:
        seq_trials: list[float] = []
        par_trials: list[float] = []
        # one warmup per mode (discarded)
        await time_mode(make_workflow(audits), 1)
        await time_mode(make_workflow(audits), 8)
        for _ in range(args.trials):
            seq_trials.append(await time_mode(make_workflow(audits), 1))
            par_trials.append(await time_mode(make_workflow(audits), 8))
        nodes = make_workflow(audits)
        sequential_total = sum(n.latency_ms for n in nodes)
        from backend.engine.dag_runner import parallel_lower_bound_ms
        bound_runner = DAGRunner(nodes, step_fn=simulated_step)
        critical_ms = parallel_lower_bound_ms(bound_runner)
        seq_s, par_s = stats(seq_trials), stats(par_trials)
        speedup = round(seq_s["median_ms"] / par_s["median_ms"], 2)
        ceiling = round(sequential_total / critical_ms, 2)
        row = {
            "config": label, "steps": len(nodes), "fan_out": audits,
            "sequential": {**seq_s, "trials_ms": [round(v, 1) for v in seq_trials]},
            "parallel": {**par_s, "trials_ms": [round(v, 1) for v in par_trials]},
            "critical_path_ms": critical_ms, "sequential_total_ms": sequential_total,
            "median_speedup": speedup, "amdahl_ceiling_speedup": ceiling,
        }
        results.append(row)
        print(f"{label}: seq median {seq_s['median_ms']} ms (IQR {seq_s['iqr_ms']}) | "
              f"par median {par_s['median_ms']} ms (IQR {par_s['iqr_ms']}) | "
              f"speedup {speedup}x (ceiling {ceiling}x)")

    payload = {
        "generator": "python scripts/benchmark_dag.py",
        "method": "same DAGRunner + sleeping step fns; sequential=max_workers=1, parallel=max_workers=8; "
                  "warmup discarded; median/IQR over all trials",
        "trials_per_configuration": args.trials,
        "theme": THEME,
        "configurations": results,
    }
    widest_speedup = results[-1]["median_speedup"] if results else 0.0
    if args.check:
        ok = widest_speedup >= min_speedup
        print(f"threshold check: widest median speedup {widest_speedup}x >= {min_speedup}x → {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1

    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "dag_benchmark_results.json").write_text(json.dumps(payload, indent=2) + "\n")
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    (BENCH_DIR / "results.json").write_text(json.dumps(payload, indent=2) + "\n")  # canonical raw-trials path
    threshold_path.write_text(json.dumps(
        {"min_median_speedup_widest": min_speedup,
         "applies_to": "median speedup of the widest configuration (12-step) in dag_benchmark_results.json",
         "generator": "python scripts/benchmark_dag.py --check"}, indent=2) + "\n")
    write_chart(results)
    print(f"Wrote chart + results (widest speedup {widest_speedup}x, threshold {min_speedup}x)")
    return 0 if widest_speedup >= min_speedup else 1


def write_chart(rows: list[dict]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = [r["config"] for r in rows]
    seq_med = [r["sequential"]["median_ms"] for r in rows]
    par_med = [r["parallel"]["median_ms"] for r in rows]
    seq_err = [[r["sequential"]["median_ms"] - r["sequential"]["q1_ms"] for r in rows],
               [r["sequential"]["q3_ms"] - r["sequential"]["median_ms"] for r in rows]]
    par_err = [[r["parallel"]["median_ms"] - r["parallel"]["q1_ms"] for r in rows],
               [r["parallel"]["q3_ms"] - r["parallel"]["median_ms"] for r in rows]]
    x = list(range(len(rows)))
    w = 0.36
    fig, ax = plt.subplots(figsize=(11, 5.6), dpi=300)
    fig.patch.set_facecolor(THEME["bg"])
    ax.set_facecolor(THEME["bg"])
    b1 = ax.bar([i - w / 2 for i in x], seq_med, width=w, label="Sequential (median, IQR whiskers)",
                color=THEME["sequential"], edgecolor=THEME["text"], linewidth=0.7)
    b2 = ax.bar([i + w / 2 for i in x], par_med, width=w, label="Topological parallel DAG (median, IQR whiskers)",
                color=THEME["parallel"], edgecolor="none")
    ax.errorbar([i - w / 2 for i in x], seq_med, yerr=seq_err, fmt="none", ecolor=THEME["text"], capsize=4, lw=1.1)
    ax.errorbar([i + w / 2 for i in x], par_med, yerr=par_err, fmt="none", ecolor=THEME["text"], capsize=4, lw=1.1)
    # Amdahl ceiling: critical-path bound across each parallel bar
    for i, r in enumerate(rows):
        crit = r["critical_path_ms"]
        ax.hlines(crit, i + w / 2 - w / 2 - 0.06, i + w / 2 + w / 2 + 0.06,
                  colors=THEME["text"], linestyles="--", linewidth=1.6)
        ax.annotate(f"{r['median_speedup']}× speedup\n(ceiling {r['amdahl_ceiling_speedup']}×)",
                    (i + w / 2, max(seq_med[i], par_med[i]) * 1.22), ha="center",
                    fontsize=10.5, color="#4ADE80", fontweight="bold")
    for bars in (b1, b2):
        for b in bars:
            ax.annotate(f"{int(b.get_height())} ms", (b.get_x() + b.get_width() / 2, b.get_height() * 1.03),
                        ha="center", va="bottom", fontsize=10, color=THEME["text"], fontweight="bold")
    ax.hlines(0, -0.6, len(rows) - 0.4, colors=THEME["text"], linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, color=THEME["text"], fontsize=12)
    ax.set_ylabel("Wall-clock execution time (ms) — median over N trials", color=THEME["text"], fontsize=12)
    ax.set_title("Sequential vs Topological-Parallel DAG — median ± IQR (N trials)",
                 color=THEME["text"], fontsize=15, fontweight="bold", pad=14)
    ax.tick_params(colors=THEME["text"])
    ax.set_ylim(0, max(seq_med) * 1.45)
    for spine in ax.spines.values():
        spine.set_color("#334155")
    ax.yaxis.grid(True, color="#1E293B", linewidth=0.8)
    ax.set_axisbelow(True)
    leg = ax.legend(frameon=False, fontsize=11, loc="upper left")
    for t in leg.get_texts():
        t.set_color(THEME["text"])
    ax.annotate("┄ critical-path bound (Amdahl ceiling)", (len(rows) - 1.62, max(seq_med) * 1.16),
                fontsize=10.5, color=THEME["text"])
    fig.text(0.01, 0.01, "Source: scripts/benchmark_dag.py — raw trials in docs/assets/dag_benchmark_results.json "
                         "(Lightspeed India Warpspeed ’25)", color="#8B949E", fontsize=8.5)
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    out = ASSETS / "dag_parallel_speedup.png"
    fig.savefig(out, dpi=300, facecolor=fig.get_facecolor())
    print(f"Wrote {out}")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
