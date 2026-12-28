"""Generate docs/assets/dag_execution.svg — an animated execution DAG.

Reads the real diligence-v1 workflow (backend.domain.workflows), lays nodes
out by topological level, and animates a full execution timeline with SMIL:
each node pulses while running and turns accent-filled when complete; edges
fade in as their source finishes. The gate step is badged. Timeline length =
the workflow's critical path (gate *wait* time excluded, step latency only).

Self-contained SVG (no external assets), GitHub-safe. Regenerate anytime:
    python scripts/make_dag_svg.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "assets" / "dag_execution.svg"

BG = "#0D1117"
PANEL = "#111826"
TEXT = "#E6EDF3"
DIM = "#7D8590"
ACCENT = "#00D9FF"
EDGE = "#2A5A84"
PENDING_STROKE = "#163A5F"
WARN = "#F59E0B"

W, H = 1020, 404
NODE_W, NODE_H = 186, 56
COL_X = [18, 272, 526, 780]
ACTIVE_FRAC = 0.85  # timeline occupies first 85% of the loop, then holds/resets
EPS = 0.002


def frac(ms: int, total_ms: int) -> float:
    return ACTIVE_FRAC * ms / total_ms


def points(pairs: list[tuple[float, float]]) -> tuple[str, str]:
    """SMIL values/keyTimes with strictly increasing keyTimes."""
    pairs = sorted(pairs)
    fixed: list[tuple[float, float]] = []
    last = -EPS
    for t, v in pairs:
        t = max(t, last + EPS)
        t = min(t, 1.0)
        fixed.append((t, v))
        last = t
    fixed[-1] = (1.0, fixed[-1][1])
    values = ";".join(str(v) for _, v in fixed)
    times = ";".join(f"{t:.4f}" for t, _ in fixed)
    return values, times


def animate(values: str, times: str, dur: str) -> str:
    return (f'<animate attributeName="opacity" values="{values}" keyTimes="{times}" '
            f'calcMode="linear" dur="{dur}" repeatCount="indefinite"/>')


def main() -> int:
    from backend.domain.models import DAGNode
    from backend.domain.workflows import DEMO_WORKFLOW

    steps = {raw["id"]: DAGNode(**raw) for raw in DEMO_WORKFLOW["steps"]}
    # schedule: start = max(dep ends); end = start + latency
    start: dict[str, int] = {}
    end: dict[str, int] = {}

    def schedule(sid: str) -> None:
        if sid in end:
            return
        for dep in steps[sid].depends_on:
            schedule(dep)
        start[sid] = max([end[d] for d in steps[sid].depends_on], default=0)
        end[sid] = start[sid] + steps[sid].latency_ms

    for sid in steps:
        schedule(sid)
    total_ms = max(end.values())
    sequential_ms = sum(s.latency_ms for s in steps.values())
    speedup = sequential_ms / total_ms

    # levels for layout
    level: dict[str, int] = {}

    def lev(sid: str) -> int:
        if sid not in level:
            level[sid] = 0 if not steps[sid].depends_on else 1 + max(lev(d) for d in steps[sid].depends_on)
        return level[sid]

    by_level: dict[int, list[str]] = {}
    for sid in steps:
        by_level.setdefault(lev(sid), []).append(sid)
    pos: dict[str, tuple[int, int]] = {}
    row_ys = [118, 194, 270]
    for lv, ids in by_level.items():
        ids.sort(key=lambda s: start[s])
        ys = [194] if len(ids) == 1 else row_ys[: len(ids)]
        for sid, y in zip(ids, ys, strict=True):
            pos[sid] = (COL_X[lv], y)

    cycle = f"{max(6.0, total_ms / 1000 * 0.9):.1f}s"
    out: list[str] = []
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{H}" rx="16" fill="{BG}"/>')
    out.append(f'<text x="24" y="36" font-family="Segoe UI, Inter, sans-serif" font-size="19" font-weight="700" fill="{TEXT}">diligence-v1 — parallel execution timeline</text>')
    out.append(f'<text x="24" y="60" font-family="Segoe UI, Inter, sans-serif" font-size="12.5" fill="{DIM}">Critical path {total_ms/1000:.1f}s vs {sequential_ms/1000:.1f}s sequential ({speedup:.2f}x) · gate wait excluded · step latency from backend/domain/workflows.py</text>')

    # edges first (under nodes)
    for sid, step in steps.items():
        x2, y2 = pos[sid]
        for dep in step.depends_on:
            x1, y1 = pos[dep]
            sx, sy = x1 + NODE_W, y1 + NODE_H // 2
            tx, ty = x2, y2 + NODE_H // 2
            mx = (sx + tx) // 2
            ef = frac(end[dep], total_ms)
            vals, times = points([(0, 0.12), (ef, 0.12), (ef + EPS, 0.95), (0.97, 0.95), (1, 0.12)])
            out.append(
                f'<path d="M{sx},{sy} C{mx},{sy} {mx},{ty} {tx},{ty}" fill="none" stroke="{ACCENT}" '
                f'stroke-width="2" stroke-dasharray="6 5" opacity="0.12">'
                f'<animate attributeName="stroke-dashoffset" from="0" to="-22" dur="0.8s" repeatCount="indefinite"/>'
                f'{animate(vals, times, cycle)}</path>')

    # nodes
    for sid, step in steps.items():
        x, y = pos[sid]
        sf, ef = frac(start[sid], total_ms), frac(end[sid], total_ms)
        run_vals, run_times = points([(0, 0), (sf, 0), (sf + EPS, 0.40), (ef, 0.40), (ef + EPS, 0), (1, 0)])
        done_vals, done_times = points([(0, 0), (ef, 0), (ef + EPS, 0.22), (0.97, 0.22), (1, 0)])
        gate = step.requires_approval
        out.append('<g>')
        out.append(f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="10" fill="{PANEL}" stroke="{PENDING_STROKE if not gate else WARN}" stroke-width="1.5"/>')
        out.append(f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="10" fill="{ACCENT}" opacity="0">{animate(run_vals, run_times, cycle)}</rect>')
        out.append(f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="10" fill="{ACCENT}" opacity="0">{animate(done_vals, done_times, cycle)}</rect>')
        out.append(f'<text x="{x + 12}" y="{y + 22}" font-family="Segoe UI, Inter, sans-serif" font-size="12.5" font-weight="700" fill="{TEXT}">{step.agent}</text>')
        out.append(f'<text x="{x + 12}" y="{y + 40}" font-family="Consolas, monospace" font-size="10" fill="{DIM}">{sid} · {step.latency_ms:,}ms</text>')
        if gate:
            out.append(f'<text x="{x + NODE_W - 12}" y="{y + 20}" text-anchor="end" font-family="Consolas, monospace" font-size="9" font-weight="700" fill="{WARN}">GATE</text>')
        out.append('</g>')

    # sequential vs parallel bars
    bar_y = 352
    seq_w = int(560 * sequential_ms / sequential_ms)
    par_w = int(560 * total_ms / sequential_ms)
    out.append(f'<text x="24" y="{bar_y - 6}" font-family="Segoe UI, Inter, sans-serif" font-size="11" fill="{DIM}">Sequential {sequential_ms/1000:.1f}s</text>')
    out.append(f'<rect x="24" y="{bar_y}" width="{seq_w}" height="9" rx="4.5" fill="{EDGE}"/>')
    out.append(f'<rect x="24" y="{bar_y + 14}" width="{par_w}" height="9" rx="4.5" fill="{ACCENT}"/>')
    out.append(f'<text x="{24 + par_w + 10}" y="{bar_y + 22}" font-family="Segoe UI, Inter, sans-serif" font-size="11" fill="{TEXT}">Parallel critical path {total_ms/1000:.1f}s · {speedup:.2f}x</text>')
    out.append(f'<text x="{W - 24}" y="{H - 8}" text-anchor="end" font-family="Consolas, monospace" font-size="10" fill="{DIM}">scripts/make_dag_svg.py</text>')
    out.append('</svg>')

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(out) + "\n")
    print(f"Wrote {OUT} (critical {total_ms}ms, sequential {sequential_ms}ms, {speedup:.2f}x, cycle {cycle})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
