"""Generate docs/assets/banner.svg — the README hero banner (original art).

Hand-built SVG primitives: deep-space gradient, a lightning-bolt swoosh
(our own path, echoing the Speedtest-style Warpspeed mark), a connected-DAG
node motif on the right, and the wordmark set in a heavy sans. Self-hosted
(no third-party render service), theme-independent (dark card on any bg).

Usage:  python scripts/make_banner.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets" / "banner.svg"

W, H = 1280, 340


def main() -> int:
    # DAG motif: node centers (x, y, r, filled?)
    nodes = [
        (880, 170, 13, True),
        (980, 96, 10, False), (982, 170, 10, False), (980, 244, 10, False),
        (1086, 170, 12, True),
        (1182, 170, 13, True),
    ]
    edges = [(0, 1), (0, 2), (0, 3), (1, 4), (2, 4), (3, 4), (4, 5)]
    parts: list[str] = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img">')
    parts.append(
        '<defs>'
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#0D1117"/><stop offset="0.55" stop-color="#0B1D33"/>'
        '<stop offset="1" stop-color="#163A5F"/></linearGradient>'
        '<linearGradient id="bolt" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#00D9FF"/><stop offset="1" stop-color="#F97316"/></linearGradient>'
        '<linearGradient id="word" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#E6EDF3"/><stop offset="0.62" stop-color="#E6EDF3"/>'
        '<stop offset="0.78" stop-color="#00D9FF"/><stop offset="1" stop-color="#7DD3FC"/></linearGradient>'
        '<radialGradient id="glow" cx="0.72" cy="0.5" r="0.55">'
        '<stop offset="0" stop-color="#00D9FF" stop-opacity="0.22"/><stop offset="1" stop-color="#00D9FF" stop-opacity="0"/>'
        '</radialGradient>'
        '</defs>')
    parts.append(f'<rect x="0" y="0" width="{W}" height="{H}" rx="20" fill="url(#bg)"/>')
    parts.append(f'<rect x="0" y="0" width="{W}" height="{H}" rx="20" fill="url(#glow)"/>')
    # subtle dot grid
    dots = []
    for gx in range(40, W, 46):
        for gy in range(28, H, 46):
            if gx > 820:
                continue
            dots.append(f'<circle cx="{gx}" cy="{gy}" r="1.3" fill="#E6EDF3" opacity="0.07"/>')
    parts.append("".join(dots))
    # bolt mark (original path) in a rounded tile
    parts.append(
        '<g transform="translate(56,58)">'
        '<rect x="0" y="0" width="92" height="92" rx="22" fill="#0D1117" fill-opacity="0.55" stroke="#00D9FF" stroke-opacity="0.5"/>'
        '<path d="M54 10 L26 50 L44 50 L34 82 L68 40 L49 40 Z" fill="url(#bolt)"/>'
        '</g>')
    # wordmark + tagline
    parts.append(
        '<text x="176" y="118" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="64" font-weight="800" letter-spacing="0.5" fill="url(#word)">WARPSPEED</text>')
    parts.append(
        '<text x="178" y="162" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="30" font-weight="600" letter-spacing="7" fill="#7DD3FC">AGENT DASHBOARD</text>')
    parts.append(
        '<text x="178" y="202" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="17" fill="#A8B8C8">'
        'Multi-agent orchestration control plane — parallel DAG execution,</text>')
    parts.append(
        '<text x="178" y="228" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="17" fill="#A8B8C8">'
        'crash-safe checkpoints, human-in-the-loop gates, exactly-once streaming.</text>')
    # speed lines under tagline
    for i, (wlen, op) in enumerate([(210, 0.85), (150, 0.55), (95, 0.35)]):
        parts.append(f'<rect x="178" y="{242 + i * 12}" width="{wlen}" height="4" rx="2" fill="#00D9FF" opacity="{op}"/>')
    # origin pill, bottom-left
    parts.append(
        '<g transform="translate(56,282)">'
        '<rect x="0" y="0" width="336" height="34" rx="17" fill="#F97316" fill-opacity="0.14" stroke="#F97316" stroke-opacity="0.65"/>'
        '<text x="168" y="22" text-anchor="middle" font-family="Inter, Segoe UI, Arial, sans-serif" font-size="14" font-weight="600" fill="#FDA45C">★ Lightspeed India Warpspeed ’25</text>'
        '</g>')
    # DAG motif edges + nodes
    for a, b in edges:
        x1, y1, _, _ = nodes[a]
        x2, y2, _, _ = nodes[b]
        mx = (x1 + x2) // 2
        parts.append(f'<path d="M{x1},{y1} C{mx},{y1} {mx},{y2} {x2},{y2}" fill="none" stroke="#00D9FF" stroke-opacity="0.55" stroke-width="2.5"/>')
    for x, y, r, filled in nodes:
        if filled:
            parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#00D9FF"/><circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="#E6EDF3" stroke-opacity="0.7" stroke-width="2"/>')
        else:
            parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#0D1117" stroke="#7DD3FC" stroke-width="2.5"/>')
    parts.append('</svg>')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts) + "\n")
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
