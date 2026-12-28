"""Benchmark: sequential chain vs topological-parallel DAG execution.

Generates docs/assets/dag_parallel_speedup.png (300 DPI) comparing wall time
for 3-, 5- and 8-step workflows. Uses the real DAGRunner so the chart reflects
actual scheduler behaviour (thread-pool, level-by-level), not made-up numbers.

Usage: python scripts/benchmark_dag.py
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.engine.dag_runner import DAGNode, DAGRunner, sequential_baseline_ms  # noqa: E402


def make_workflow(n: int) -> list[DAGNode]:
    """Fan-out workflow: 1 ingest -> (n-2) parallel audits -> 1 join."""
    nodes = [DAGNode(id="ingest", agent="Ingest", task="ingest data room",
                     latency_ms=600, approx_input_tokens=8000, approx_output_tokens=1000)]
    audits = max(1, n - 2)
    for i in range(audits):
        nodes.append(DAGNode(id=f"audit_{i}", agent=f"Audit {i+1}", task=f"audit track {i+1}",
                             depends_on=["ingest"], latency_ms=800 + i * 150,
                             approx_input_tokens=3000, approx_output_tokens=1500))
    nodes.append(DAGNode(id="join", agent="Synthesis", task="synthesize findings",
                         depends_on=[f"audit_{i}" for i in range(audits)],
                         latency_ms=900, approx_input_tokens=4000, approx_output_tokens=2000))
    return nodes


def simulated_step(node, upstream):
    time.sleep(node.latency_ms / 1000.0)  # real sleep so parallelism shows in wall time
    return {"ok": node.id}


async def time_parallel(nodes) -> float:
    runner = DAGRunner(nodes, step_fn=simulated_step, retry_delay_s=0.01)
    await runner.run()
    return runner.results and (sum(r.latency_ms for r in runner.results.values()) or 0)


async def main() -> None:
    rows = []
    for n in (3, 5, 8):
        nodes = make_workflow(n)
        seq_ms = sequential_baseline_ms(nodes)
        started = time.perf_counter()
        runner = DAGRunner(nodes, step_fn=simulated_step, retry_delay_s=0.01)
        await runner.run()
        par_ms = int((time.perf_counter() - started) * 1000)
        rows.append((n, seq_ms, par_ms, round(seq_ms / max(par_ms, 1), 2)))
        print(f"{n}-step workflow: sequential={seq_ms} ms  parallel={par_ms} ms  speedup={seq_ms/max(par_ms,1):.2f}x")

    # ---- chart (300 DPI) -------------------------------------------------
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = [f"{r[0]}-step" for r in rows]
    seq = [r[1] for r in rows]
    par = [r[2] for r in rows]
    x = range(len(rows))
    w = 0.36

    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=300)
    fig.patch.set_facecolor("#0b1220")
    ax.set_facecolor("#0b1220")
    bars1 = ax.bar([i - w / 2 for i in x], seq, width=w, label="Sequential chain", color="#f97316", edgecolor="none")
    bars2 = ax.bar([i + w / 2 for i in x], par, width=w, label="Topological parallel DAG", color="#22d3ee", edgecolor="none")
    for bars in (bars1, bars2):
        for b in bars:
            ax.annotate(f"{int(b.get_height())} ms", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=10, color="white", fontweight="bold")
    for i, r in enumerate(rows):
        ax.annotate(f"{r[3]}x speedup", (i, max(seq[i], par[i]) * 1.12), ha="center",
                    fontsize=11, color="#4ade80", fontweight="bold")
    ax.set_xticks(list(x)); ax.set_xticklabels(labels, color="white", fontsize=12)
    ax.set_ylabel("Wall-clock execution time (ms)", color="white", fontsize=12)
    ax.set_title("Sequential vs Topological-Parallel DAG Execution — WarpSpeed Dashboard",
                 color="white", fontsize=15, fontweight="bold", pad=16)
    ax.tick_params(colors="white"); ax.set_ylim(0, max(seq) * 1.42)
    for spine in ax.spines.values():
        spine.set_color("#334155")
    ax.yaxis.grid(True, color="#1e293b", linewidth=0.8); ax.set_axisbelow(True)
    leg = ax.legend(frameon=False, fontsize=11)
    for t in leg.get_texts():
        t.set_color("white")
    fig.text(0.01, 0.01, "Source: scripts/benchmark_dag.py — real DAGRunner with sleeping step fns (Lightspeed India Warpspeed '25)",
             color="#94a3b8", fontsize=8)
    out = Path(__file__).resolve().parents[1] / "docs" / "assets" / "dag_parallel_speedup.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(out, dpi=300, facecolor=fig.get_facecolor())
    print(f"Wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
