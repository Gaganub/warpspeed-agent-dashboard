"""Load test: run-completion latency percentiles under concurrency.

Drives the real HTTP API with N concurrent runs (support-triage-v1,
auto_approve) per level and records create→completed wall time per run.
Each run's steps sleep their declared latency in level order on the server,
so this measures the control plane under load (thread pool + checkpoint
fsync contention), not just the client.

Outputs benchmarks/load_results.json (raw per-run latencies + percentiles).

Usage:
    uvicorn backend.main:app --port 8000        # terminal 1
    python scripts/load_test.py [--base-url http://localhost:8000]
                                [--levels 1,10,50] [--poll-s 0.1]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks" / "load_results.json"
WORKFLOW = "support-triage-v1"


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = rank - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


async def one_run(client, base: str, poll_s: float, timeout_s: float) -> float:
    """Create one run and poll to completion; return wall seconds."""
    headers = {}
    if os.environ.get("WARPSPEED_API_KEYS_OPERATOR"):
        headers["X-API-Key"] = os.environ["WARPSPEED_API_KEYS_OPERATOR"]
    start = time.perf_counter()
    resp = await client.post(f"{base}/v1/runs", json={"workflow_id": WORKFLOW, "auto_approve": True},
                             headers=headers)
    resp.raise_for_status()
    run_id = resp.json()["run_id"]
    deadline = start + timeout_s
    while time.perf_counter() < deadline:
        detail = (await client.get(f"{base}/v1/runs/{run_id}", headers=headers)).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return time.perf_counter() - start
        await asyncio.sleep(poll_s)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


async def run_level(client, base: str, concurrency: int, poll_s: float) -> dict:
    results = await asyncio.gather(
        *[one_run(client, base, poll_s, timeout_s=120) for _ in range(concurrency)])
    vals = sorted(round(v * 1000, 1) for v in results)
    return {
        "concurrency": concurrency,
        "runs": concurrency,
        "latency_ms": {
            "p50": round(percentile(vals, 50), 1),
            "p95": round(percentile(vals, 95), 1),
            "p99": round(percentile(vals, 99), 1),
            "min": vals[0], "max": vals[-1],
            "median": round(statistics.median(vals), 1),
        },
        "trials_ms": vals,
    }


async def amain(base: str, levels: list[int], poll_s: float) -> int:
    import httpx

    async with httpx.AsyncClient(timeout=130) as client:
        health = await client.get(f"{base}/v1/health")
        if health.status_code != 200:
            print(f"backend not healthy at {base}: {health.status_code}", file=sys.stderr)
            return 1
        rows = []
        for n in levels:
            row = await run_level(client, base, n, poll_s)
            rows.append(row)
            lat = row["latency_ms"]
            print(f"concurrency={n:3d}  p50={lat['p50']:8.1f}ms  p95={lat['p95']:8.1f}ms  p99={lat['p99']:8.1f}ms  max={lat['max']:.1f}ms")
    payload = {
        "generator": "python scripts/load_test.py",
        "method": f"POST /v1/runs ({WORKFLOW}, auto_approve) xN concurrent; create-to-completed wall time; "
                  "server steps sleep declared latency per topological level",
        "levels": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"Wrote {OUT}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("LOAD_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--levels", default="1,10,50")
    parser.add_argument("--poll-s", type=float, default=0.1)
    args = parser.parse_args()
    levels = [int(x) for x in args.levels.split(",") if x.strip()]
    return asyncio.run(amain(args.base_url.rstrip("/"), levels, args.poll_s))


if __name__ == "__main__":
    raise SystemExit(main())
