"""SSE wire formatting and fan-out policy (ADR-0003).

Events are persisted before fan-out; a slow consumer's bounded queue drops
its backlog and receives a single `resync_required` marker, after which the
stream generator replays the gap from the persisted log. Producers (the
scheduler) never block on a consumer.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from typing import Any


def format_sse(event: dict[str, Any]) -> str:
    seq = event.get("seq")
    lines = []
    if seq is not None:
        lines.append(f"id: {seq}")
    lines.append(f"event: {event.get('type', 'message')}")
    lines.append(f"data: {json.dumps(event)}")
    return "\n".join(lines) + "\n\n"


def fanout(subscribers: set[asyncio.Queue[dict[str, Any]]], stamped: dict[str, Any]) -> None:
    """Offer an event to every subscriber without blocking the producer."""
    for q in list(subscribers):
        try:
            q.put_nowait(stamped)
        except asyncio.QueueFull:
            while not q.empty():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    break
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait({"type": "resync_required", "run_id": stamped.get("run_id", ""),
                              "seq": stamped.get("seq"), "ts": time.time()})
